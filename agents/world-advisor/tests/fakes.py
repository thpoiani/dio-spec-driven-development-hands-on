"""Doubles das portas do WorldAdvisor — sem rede, sem broker, sem MCP."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any, Callable

from langchain_core.messages import BaseMessage

from world_advisor.models import GameEvent, RecommendationDraft


class FakeWikiRetriever:
    def __init__(self, pages: dict[str, str] | None = None) -> None:
        self.pages = pages or {}
        self.queries: list[str] = []
        self.fail_times = 0

    def search(self, query: str) -> list[str]:
        self.queries.append(query)
        if self.fail_times > 0:
            self.fail_times -= 1
            raise RuntimeError("MCP indisponível")
        return list(self.pages)

    def read(self, page: str) -> str:
        return self.pages[page]


class FakeAdviceModel:
    def __init__(self, draft: RecommendationDraft | None = None) -> None:
        self.draft = draft
        self.calls: list[tuple[str, dict[str, str]]] = []
        self.fail_times = 0

    def generate(self, profile: str, pages: dict[str, str]) -> RecommendationDraft:
        self.calls.append((profile, pages))
        if self.fail_times > 0:
            self.fail_times -= 1
            raise RuntimeError("LLM indisponível")
        assert self.draft is not None
        return self.draft


class FakeEventBus:
    def __init__(self) -> None:
        self.published: list[GameEvent] = []
        self.subscriptions: dict[str, list[Callable[[GameEvent], None]]] = {}

    def subscribe(self, topic: str, handler: Callable[[GameEvent], None]) -> None:
        self.subscriptions.setdefault(topic, []).append(handler)

    def publish(self, event: GameEvent) -> None:
        self.published.append(event)

    def drain(self) -> None:
        return None


class StubToolCaller:
    def __init__(self, responses: dict[str, Any]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def call(self, name: str, arguments: dict[str, Any]) -> Any:
        self.calls.append((name, arguments))
        return self.responses[name]


class StubStructuredChat:
    def __init__(self, draft: RecommendationDraft) -> None:
        self.draft = draft
        self.messages: list[list[BaseMessage]] = []

    def with_structured_output(self, schema: Any) -> "StubStructuredChat":
        self.schema = schema
        return self

    def invoke(self, messages: list[BaseMessage]) -> RecommendationDraft:
        self.messages.append(messages)
        return self.draft


class StubPublishAck:
    def __init__(self) -> None:
        self.waited = 0

    def wait_for_publish(self, timeout: float | None = None) -> None:
        self.waited += 1


class StubMqttClient:
    def __init__(self) -> None:
        self.subscriptions: list[tuple[str, int]] = []
        self.subscribe_after_connect: list[tuple[str, int]] = []
        self.published: list[tuple[str, str, int]] = []
        self.connects: list[tuple[str, int]] = []
        self.acked: list[StubPublishAck] = []
        self.on_message: Callable[[Any, Any, Any], None] | None = None
        self.on_connect: Callable[..., None] | None = None
        self.connected = False

    def connect_async(self, host: str, port: int) -> None:
        self.connects.append((host, port))

    def emit_connect(self) -> None:
        self.connected = True
        assert self.on_connect is not None
        self.on_connect(self, None, {}, 0, None)

    def loop_start(self) -> None:
        return None

    def subscribe(self, topic: str, qos: int = 0) -> None:
        self.subscriptions.append((topic, qos))
        if self.connected:
            self.subscribe_after_connect.append((topic, qos))

    def publish(self, topic: str, payload: str, qos: int = 0) -> StubPublishAck:
        self.published.append((topic, payload, qos))
        ack = StubPublishAck()
        self.acked.append(ack)
        return ack

    def emit_message(self, topic: str, envelope: dict[str, Any]) -> None:
        assert self.on_message is not None
        self.on_message(None, None, SimpleNamespace(topic=topic, payload=json.dumps(envelope)))


def profile_changed(
    profile: str = "completionist",
    session_id: str = "sessao-1",
    ts: int = 123,
    **extra: Any,
) -> GameEvent:
    return GameEvent(
        type="game/profile_changed",
        sessionId=session_id,
        ts=ts,
        data={"profile": profile, "confidence": 0.9, "signals": [], **extra},
    )
