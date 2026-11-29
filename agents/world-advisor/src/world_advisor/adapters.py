"""Adapters concretos das portas: MCP, OpenRouter e MQTT."""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import threading
from collections.abc import Callable
from dataclasses import asdict
from typing import Any, Protocol
from urllib.parse import urlparse

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from .models import GameEvent

GAME_WIKI_PREFIX = "openwiki/super-mario-world/"
DEFAULT_MODEL = "google/gemma-4-31b-it:free"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


class AdviceSchema(BaseModel):
    message: str
    wikiPage: str


class StructuredChat(Protocol):
    def with_structured_output(self, schema: type[AdviceSchema]) -> "StructuredChat": ...

    def invoke(self, messages: list[BaseMessage]) -> Any: ...


class OpenRouterAdviceModel:
    def __init__(
        self,
        chat: StructuredChat | None = None,
        api_key: str = "",
        model: str = DEFAULT_MODEL,
    ) -> None:
        if chat is None:
            chat = ChatOpenAI(
                model=model,
                api_key=api_key,
                base_url=OPENROUTER_BASE_URL,
                temperature=0,
            )
        self._chat = chat.with_structured_output(AdviceSchema)

    def generate(self, profile: str, pages: dict[str, str]) -> Any:
        page_list = "\n".join(f"- {page}" for page in pages)
        system = (
            "Você é o WorldAdvisor do Game Copilot. Escreva a dica em português do Brasil, "
            "curta e acionável. Perfil do jogador: {profile}. "
            "Cite em wikiPage exatamente uma destas páginas, sem inventar caminhos:\n{pages}"
        ).format(profile=profile, pages=page_list)
        context = "\n\n".join(f"### {page}\n{content}" for page, content in pages.items())
        return self._chat.invoke(
            [
                SystemMessage(content=system),
                HumanMessage(content=f"Prosa da wiki:\n{context}"),
            ]
        )


class ToolCaller(Protocol):
    def call(self, name: str, arguments: dict[str, Any]) -> Any: ...


class McpToolCaller:
    """Ponte síncrona para uma sessão MCP stdio persistente.

    O SDK é assíncrono e o anyio exige que abertura e fechamento aconteçam na
    mesma task: um worker dono do loop mantém a sessão viva e recebe chamadas
    por uma fila. Assim o custo de subir o `openwiki` é pago uma vez.
    """

    def __init__(
        self,
        root: str,
        command: str = "openwiki",
        args: tuple[str, ...] = ("mcp", "--host", "opencode"),
    ) -> None:
        self._root = root
        self._command = command
        self._args = args
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._thread.start()
        self._ready = asyncio.Event()
        self._done = asyncio.Event()
        self._error: BaseException | None = None
        asyncio.run_coroutine_threadsafe(self._start(), self._loop).result(timeout=30)

    async def _start(self) -> None:
        self._queue: asyncio.Queue[Any] = asyncio.Queue()
        asyncio.create_task(self._serve())
        await self._ready.wait()
        if self._error is not None:
            raise self._error

    async def _serve(self) -> None:
        params = StdioServerParameters(
            command=self._command, args=list(self._args), cwd=self._root
        )
        try:
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    self._ready.set()
                    while True:
                        item = await self._queue.get()
                        if item is None:
                            break
                        name, arguments, future = item
                        try:
                            future.set_result(await session.call_tool(name, arguments))
                        except BaseException as exc:  # noqa: BLE001 - propagate to caller
                            future.set_exception(exc)
        except BaseException as exc:  # noqa: BLE001 - report startup failure
            self._error = exc
            self._ready.set()
        finally:
            self._done.set()

    def call(self, name: str, arguments: dict[str, Any]) -> Any:
        future: concurrent.futures.Future[Any] = concurrent.futures.Future()
        self._loop.call_soon_threadsafe(
            self._queue.put_nowait, (name, arguments, future)
        )
        result = future.result(timeout=30)
        return json.loads(result.content[0].text)

    def close(self) -> None:
        asyncio.run_coroutine_threadsafe(self._shutdown(), self._loop).result(timeout=10)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=5)

    async def _shutdown(self) -> None:
        await self._queue.put(None)
        await self._done.wait()


class McpWikiRetriever:
    def __init__(self, root: str, tool_caller: ToolCaller, limit: int = 3) -> None:
        self._root = root
        self._caller = tool_caller
        self._limit = limit
        self._sections: dict[str, list[str]] = {}

    def search(self, query: str) -> list[str]:
        result = self._caller.call(
            "openwiki_search",
            {"root": self._root, "query": query, "limit": self._limit},
        )
        pages: list[str] = []
        for item in result.get("results", []):
            page, _, anchor = item["ref"][0].partition("#")
            if not page.startswith(GAME_WIKI_PREFIX):
                continue
            if page not in pages:
                pages.append(page)
            self._sections.setdefault(page, []).append(anchor)
        return pages

    def read(self, page: str) -> str:
        result = self._caller.call(
            "openwiki_read",
            {
                "root": self._root,
                "page": page,
                "sections": self._sections.get(page, []),
            },
        )
        return "\n\n".join(section["content"] for section in result.get("sections", []))


class MqttEventBus:
    def __init__(self, client: Any, mqtt_url: str = "mqtt://127.0.0.1:1883") -> None:
        self._client = client
        self._url = mqtt_url
        self._handlers: dict[str, list[Callable[[GameEvent], None]]] = {}
        self._pending: list[Any] = []
        client.on_message = self._on_message
        client.on_connect = self._on_connect

    def subscribe(self, topic: str, handler: Callable[[GameEvent], None]) -> None:
        self._handlers.setdefault(topic, []).append(handler)
        self._client.subscribe(topic, qos=1)

    def publish(self, event: GameEvent) -> None:
        # Mesmo envelope do ClientProxy.emit do Nest: `pattern` no tópico e
        # `data` com o GameEvent — é o que a ponte @EventPattern desembrulha.
        payload = json.dumps(
            {"pattern": event.type, "data": asdict(event)}, ensure_ascii=False
        )
        self._pending.append(self._client.publish(event.type, payload, qos=1))

    def drain(self) -> None:
        for ack in self._pending:
            ack.wait_for_publish(timeout=2.0)
        self._pending.clear()

    def connect(self) -> None:
        parsed = urlparse(self._url)
        self._client.connect_async(parsed.hostname or "127.0.0.1", parsed.port or 1883)
        self._client.loop_start()

    def _on_connect(
        self,
        client: Any,
        userdata: Any,
        flags: Any,
        reason: Any,
        properties: Any,
    ) -> None:
        # paho drops subscribe calls made before CONNACK; renew them here.
        for topic in self._handlers:
            client.subscribe(topic, qos=1)

    def close(self) -> None:
        self._client.loop_stop()
        self._client.disconnect()

    def _on_message(self, client: Any, userdata: Any, message: Any) -> None:
        try:
            envelope = json.loads(message.payload)
            if isinstance(envelope, dict) and "pattern" in envelope:
                envelope = envelope["data"]
            event = GameEvent(**envelope)
        except (json.JSONDecodeError, TypeError, KeyError):
            return
        for handler in self._handlers.get(event.type, []):
            handler(event)
