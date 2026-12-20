from dataclasses import dataclass

from modules.discord.application.api import (
    Catalog,
    FileKind,
    Match,
    Source,
)

__all__ = [
    "Catalog",
    "FileKind",
    "Source",
    "Match",
    "Profile",
    "Part",
    "Vector",
    "Encoded",
    "Page",
    "Ranking",
    "SemanticUnavailableError",
]

type Vector = tuple[float, ...]


class SemanticUnavailableError(Exception):
    pass


@dataclass(frozen=True, slots=True, kw_only=True)
class Profile:
    enabled: bool
    sources: frozenset[Source]
    text_key: str
    image_key: str
    video_key: str
    page_size: int
    max_bytes: int
    media_concurrency: int


@dataclass(frozen=True, slots=True, kw_only=True)
class Part:
    source: Source
    message_id: int
    attachment_id: int | None
    kind: FileKind
    size: int
    version: bytes
    content: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Encoded:
    part: Part
    vector: Vector | None = None
    failure: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Page:
    pending: tuple[Part, ...]
    cursor: tuple[int, int] | None


@dataclass(frozen=True, slots=True, kw_only=True)
class Ranking:
    matches: tuple[Match, ...]
    missing: int
    unsupported: int
