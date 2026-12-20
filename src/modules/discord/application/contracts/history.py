from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum

from modules.discord.application.contracts.sources import Source


def check_id(
    *,
    value: int,
) -> None:
    if not 0 < value < 2**63:
        raise ValueError("Discord ID outside positive bigint range")


class Origin(IntEnum):
    HISTORY = 1
    GATEWAY = 2
    REFRESH = 3


class FileKind(IntEnum):
    OTHER = 0
    IMAGE = 1
    AUDIO = 2
    VIDEO = 3
    DOCUMENT = 4
    ARCHIVE = 5


@dataclass(frozen=True, slots=True, kw_only=True)
class Attachment:
    attachment_id: int
    filename: str
    size: int
    kind: FileKind

    def __post_init__(self) -> None:
        check_id(value=self.attachment_id)


@dataclass(frozen=True, slots=True, kw_only=True)
class Message:
    message_id: int
    author_id: int
    content: str | None
    attachments: tuple[Attachment, ...] | None = ()
    edited_at: datetime | None = None
    reply_to_id: int | None = None
    kind: int = 0
    pinned: bool = False

    def __post_init__(self) -> None:
        check_id(value=self.message_id)
        check_id(value=self.author_id)

        if self.reply_to_id is not None:
            check_id(value=self.reply_to_id)

        if (self.content is None) != (self.attachments is None):
            raise ValueError("Content and attachments require a full snapshot")


@dataclass(frozen=True, slots=True, kw_only=True)
class Page:
    ids: tuple[int, ...]
    messages: tuple[Message, ...]

    def __post_init__(self) -> None:
        for value in self.ids:
            check_id(value=value)

        if len(set(self.ids)) != len(self.ids) or len(self.ids) > 100:
            raise ValueError("Invalid history page")

        if any(m.message_id not in self.ids for m in self.messages):
            raise ValueError("Message outside page")


@dataclass(frozen=True, slots=True, kw_only=True)
class Channel:
    source: Source
    guild_name: str
    name: str
    kind: int
    parent_id: int | None = None
    forum: str | None = None
    tags: tuple[tuple[int, str], ...] = ()


class State(IntEnum):
    WAITING = 0
    LOADING = 1
    DONE = 2
    BLOCKED = 3


@dataclass(frozen=True, slots=True, kw_only=True)
class Cursor:
    source: Source
    since_id: int
    before_id: int | None
    state: State
    checked_at: datetime | None
    next_attempt_at: datetime | None
    failures: int
    last_error: str | None
    revisit: bool
    pins_due: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class Gap:
    source: Source
    from_at: datetime
    until_at: datetime | None
    reason: int
