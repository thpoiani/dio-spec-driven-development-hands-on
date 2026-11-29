"""Portas do WorldAdvisor — os seams testados com doubles."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from .models import GameEvent, RecommendationDraft


class WikiRetriever(Protocol):
    def search(self, query: str) -> list[str]: ...

    def read(self, page: str) -> str: ...


class AdviceModel(Protocol):
    def generate(self, profile: str, pages: dict[str, str]) -> RecommendationDraft: ...


class EventBus(Protocol):
    def subscribe(self, topic: str, handler: Callable[[GameEvent], None]) -> None: ...

    def publish(self, event: GameEvent) -> None: ...

    def drain(self) -> None: ...
