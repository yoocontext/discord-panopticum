from dataclasses import dataclass
from datetime import (
    UTC,
    date,
    datetime,
    time,
    timedelta,
)
from typing import Literal

from modules.discord.application.api import (
    Period,
    Source,
)


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Publication:
    guild_id: int
    sources: frozenset[Source]
    profile: str
    algorithm: str = "activity/v1"

    @property
    def channels(self) -> list[int]:
        ids = sorted(
            s.channel_id for s in self.sources if s.guild_id == self.guild_id
        )

        if not ids:
            raise PermissionError

        return ids


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class AnalyticsPolicy:
    sources: frozenset[Source]
    days: int
    direction_words: int
    direction_similarity: float
    direction_support: float
    topic_similarity: float
    single_similarity: float
    single_contrast: float
    topic_contrast: float
    topic_background: int
    discussion_ms: int
    discussion_similarity: float
    neighbors: int
    turn_ms: int
    batch: int
    enabled: bool
    synthetic_guilds: frozenset[int]
    interest_similarity: float
    min_author_turns: int

    @property
    def personal_version(self) -> str:
        return f"personal/v2/{self.interest_similarity}"

    @property
    def direction_version(self) -> str:
        return (
            f"directions/v2/{min(self.direction_words, self.neighbors)}/"
            f"{self.direction_similarity}/"
            f"{self.direction_support}/{self.neighbors}"
        )

    @property
    def algorithm(self) -> str:
        return (
            f"topics/v2/{self.turn_ms}/{self.discussion_ms}/"
            f"{self.discussion_similarity}/{self.neighbors}/{self.topic_similarity}/"
            f"{self.topic_contrast}/{self.topic_background}/"
            f"{self.single_similarity}/{self.single_contrast}"
        )


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class CoverageDay:
    day: date
    built: int
    synced: bool
    gap: bool
    latest: datetime | None
    texts: int
    indexed: int
    failed: int


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Activity:
    bucket: date | None
    messages: int
    authors: int
    active_days: int
    texts: int
    indexed: int
    failed: int


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Overview:
    period: Period
    bucket: Literal["day", "month"]

    @property
    def first(self) -> date:
        return self.period.start.date()

    @property
    def last(self) -> date:
        return (self.period.end - timedelta(microseconds=1)).date()

    @property
    def edges(self) -> list[date]:
        days: set[date] = set()

        if self.period.start.time() != time.min:
            days.add(self.first)

        if self.period.end.time() != time.min:
            days.add(self.last)

        return sorted(days)


def boundary(
    *,
    at: datetime,
) -> int:
    # snowflake timestamps have millisecond resolution
    delta = at - datetime(2015, 1, 1, tzinfo=UTC)
    millis = -(-delta // timedelta(milliseconds=1))

    return millis << 22


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class TopicRank:
    direction: int | None
    status: str | None
    title: str | None
    revision: int | None
    topic: int | None
    kind: str | None
    turns: int
    discussions: int
    authors: int
    active_days: int
    channels: list[int]
    peak: date
    volume: dict[str, int]


def day_start(
    *,
    day: date,
) -> int:
    return boundary(at=datetime.combine(day, time.min, tzinfo=UTC))


@dataclass(frozen=True, slots=True, kw_only=True)
class TopicEvidence:
    topic: int
    early: list[float]
    late: list[float]


@dataclass(frozen=True, slots=True, kw_only=True)
class DirectionTopic:
    group_title: str | None
    group_status: str
    revision: int
    direction: int
    topic: int
    title: str | None
    status: str
    turns: int
    volume: dict[str, int]
