from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from modules.discord.application.contracts.statistics import (
    Activity,
    Period,
    Population,
)


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Span:
    start: datetime
    end: datetime
    count: int
    user_id: int | None
    name: str | None


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Sample:
    activity: tuple[Activity, ...]
    population: Population | None
    incomplete: bool
    channels: int
    spans: tuple[Span, ...]
    windows: tuple[Span, ...]
    current: int | None
    verified_at: datetime | None


class IStatisticsQueries(Protocol):
    async def sample(
        self,
        *,
        guild_id: int,
        ids: frozenset[int],
        period: Period,
        cutoff: datetime,
        named: bool,
    ) -> Sample: ...
