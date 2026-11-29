"""Entrypoint do agente: compõe MQTT, MCP e OpenRouter e fica assinando `game/#`."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import paho.mqtt.client as mqtt
from pydantic_settings import BaseSettings, SettingsConfigDict

from .adapters import (
    DEFAULT_MODEL,
    McpToolCaller,
    McpWikiRetriever,
    MqttEventBus,
    OpenRouterAdviceModel,
)
from .advisor import WorldAdvisor


ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    # O agente é iniciado da raiz do repo; o .env vive em agents/world-advisor/.
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    openrouter_api_key: str = ""
    world_advisor_model: str = DEFAULT_MODEL
    world_advisor_max_pages: int = 3
    mqtt_url: str = "mqtt://127.0.0.1:1883"
    world_advisor_root: str = ""


def find_repo_root(start: Path) -> str:
    for candidate in (start, *start.parents):
        if (candidate / "openwiki").is_dir():
            return str(candidate)
    raise RuntimeError("Não encontrei openwiki/ a partir de " + str(start))


def build(
    settings: Settings,
    client: Any = None,
    tool_caller: Any = None,
    chat: Any = None,
) -> tuple[MqttEventBus, WorldAdvisor, Any]:
    root = settings.world_advisor_root or find_repo_root(Path.cwd())
    if client is None:
        client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id="world-advisor"
        )
    if tool_caller is None:
        tool_caller = McpToolCaller(root)

    bus = MqttEventBus(client, settings.mqtt_url)
    retriever = McpWikiRetriever(root, tool_caller, limit=settings.world_advisor_max_pages)
    model = OpenRouterAdviceModel(
        chat=chat,
        api_key=settings.openrouter_api_key,
        model=settings.world_advisor_model,
    )
    advisor = WorldAdvisor(retriever, model, bus, max_pages=settings.world_advisor_max_pages)
    return bus, advisor, tool_caller


def main() -> None:
    settings = Settings()
    bus, _, tool_caller = build(settings)
    bus.connect()
    print("[world-advisor] assinando game/profile_changed", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        bus.drain()
        bus.close()
        tool_caller.close()


if __name__ == "__main__":
    main()
