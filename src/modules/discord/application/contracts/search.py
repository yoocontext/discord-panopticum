from dataclasses import dataclass
from enum import StrEnum

from modules.discord.application.contracts.history import (
    FileKind,
    Message,
)
from modules.discord.application.contracts.sources import Source
from modules.discord.application.contracts.statistics import Period


class LexicalMode(StrEnum):
    EXACT = "exact"
    FTS = "fts"


@dataclass(frozen=True, slots=True, kw_only=True)
class Filters:
    guild_ids: frozenset[int] | None = None
    channel_ids: frozenset[int] | None = None
    thread_ids: frozenset[int] | None = None
    author_id: int | None = None
    period: Period | None = None
    pinned: bool | None = None
    has_replies: bool | None = None
    has_files: bool | None = None
    filename: str | None = None
    file_kind: FileKind | None = None
    tag_id: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Record:
    source: Source
    message: Message

    @property
    def jump_url(self) -> str:
        return (
            f"https://discord.com/channels/{self.source.guild_id}/"
            f"{self.source.channel_id}/{self.message.message_id}"
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Match:
    record: Record
    score: float
    text_match: bool
    file_ids: tuple[int, ...]
    best_file: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Surroundings:
    original: Message
    before: tuple[Message, ...]
    after: tuple[Message, ...]
    parent: Message | None
    replies: tuple[Message, ...]
    breaks: frozenset[int]
    incomplete: bool
