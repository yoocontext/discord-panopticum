from dataclasses import dataclass
from datetime import date


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Observation:
    author: int
    identity: int
    point: list[float] | None
    prior: bool
    topic: int


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Interest:
    author: int
    identity: int
    turns: int
    topics: dict[int, int]
    anchor: list[float] | None
    center: list[float] | None


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Centroids:
    month: date | None
    texts: int
    indexed: int
    authors: int
    by_message: float | None
    balanced: float | None
    distance: float | None


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class InterestVolume:
    month: date
    identity: int
    turns: int
    distance: float | None


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Projection:
    topic: int
    title: str | None
    turns: int
    server: int
    total: int


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Overlap:
    identity: int
    topic: int
    title: str | None
    turns: int


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Personal:
    overlaps: dict[int, Overlap]
    name: str | None
    centers: list[Centroids]
    groups: list[InterestVolume]
    projection: list[Projection]
    minimum: int
    version: str
