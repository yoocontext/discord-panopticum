from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from modules.discord.application.contracts.history import (
    Channel,
    Message,
    Page,
)
from modules.discord.application.contracts.sources import Source


class UnavailableError(Exception):
    def __init__(
        self,
        *,
        reason: str,
        delay: float | None = None,
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.delay = delay


@dataclass(frozen=True, slots=True, kw_only=True)
class Connection:
    ready: bool
    latency: float | None
    intents: int
    content: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class Original:
    message: Message
    jump_url: str
    attachment_url: str | None


class IHistory(Protocol):
    def status(self) -> Connection: ...

    async def channel(
        self,
        *,
        source: Source,
        reader_id: int,
    ) -> Channel: ...

    async def page(
        self,
        *,
        source: Source,
        before_id: int | None,
    ) -> Page: ...

    async def original(
        self,
        *,
        source: Source,
        message_id: int,
        attachment_id: int | None = None,
    ) -> Original | None: ...

    async def media(
        self,
        *,
        source: Source,
        message_id: int,
        attachment_id: int,
        size: int,
    ) -> bytes | None: ...

    async def pins(
        self,
        *,
        source: Source,
    ) -> dict[int, datetime | None]: ...


class IConnectionEvents(Protocol):
    removed: set[int]

    def invalidate(
        self,
        *,
        lost: bool = False,
    ) -> None: ...
