"""Formato do contrato `game/#` espelhado em camelCase, como no código TypeScript."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

RECOMMENDATIONS_TOPIC = "game/recommendations"


@dataclass(frozen=True)
class GameEvent:
    type: str
    sessionId: str
    ts: int
    data: dict[str, Any]


@dataclass(frozen=True)
class Evidence:
    wikiPage: str
    events: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class RecommendationDraft:
    message: str
    wikiPage: str


@dataclass(frozen=True)
class RecommendationData:
    source: str
    profile: str
    message: str
    evidence: Evidence


def recommendation_event(event: GameEvent, data: RecommendationData) -> GameEvent:
    return GameEvent(
        type=RECOMMENDATIONS_TOPIC,
        sessionId=event.sessionId,
        ts=event.ts,
        data=asdict(data),
    )
