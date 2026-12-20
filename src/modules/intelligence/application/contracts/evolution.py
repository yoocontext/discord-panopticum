from dataclasses import dataclass
from datetime import date, datetime

from modules.discord.application.api import Period


@dataclass(frozen=True, slots=True, kw_only=True)
class Transition:
    month: date
    topic: int
    kind: str
    distance: float | None


@dataclass(frozen=True, slots=True, kw_only=True)
class TopicMonth:
    month: date
    topic: int
    status: str
    title: str | None
    revision: int
    published_at: datetime
    total: int
    noise: int
    covered: int
    turns: int
    days: int
    indexed: int
    samples: int
    spread: float | None
    day_spread: float | None
    parents: list[Transition]
    children: list[Transition]
    members: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class Baseline:
    period: Period
    complete: bool
    turns: int | None
    volume: dict[int, int]
