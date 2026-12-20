from dataclasses import dataclass
from datetime import (
    UTC,
    datetime,
)
from typing import Literal

from modules.discord.application.api import (
    Filters,
    Record,
    Source,
)
from modules.intelligence.application.contracts.embedding import Vector


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Point:
    record: Record
    stamp: bytes
    vector: Vector | None

    @property
    def id(self) -> int:
        return self.record.message.message_id

    @property
    def at(self) -> datetime:
        return datetime.fromtimestamp(
            ((self.id >> 22) + 1420070400000) / 1000, UTC
        )


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Snapshot:
    sources: frozenset[Source]
    versions: dict[int, bytes]
    members: frozenset[int]


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Selection:
    sources: frozenset[Source]
    filters: Filters = Filters()
    ref: str | None = None
    other: str | None = None
    operation: Literal["union", "intersection", "difference"] | None = None
    contains: str | None = None
    ids: frozenset[int] | None = None
    before: int | None = None


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Group:
    ref: str
    size: int
    key: str
    participants: int
    active_days: int
    first_at: datetime
    mean_length: float
    indexed: int
    anchors: tuple[str, ...] = ()
    spread: float | None = None
