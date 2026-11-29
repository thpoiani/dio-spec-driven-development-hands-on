"""Doubles das portas do WorldAdvisor — sem rede, sem broker, sem MCP."""

from __future__ import annotations

from typing import Any, Callable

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
