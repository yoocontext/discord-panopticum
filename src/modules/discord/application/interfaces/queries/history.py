from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from modules.discord.application.contracts.history import (
    Channel,
    Cursor,
    Gap,
    Message,
    Origin,
    State,
)
from modules.discord.application.contracts.sources import Source


@dataclass(frozen=True, slots=True, kw_only=True)
class Snapshot:
    messages: dict[int, Message]
    revisions: dict[int, int]
    deleted: frozenset[int]


class IHistoryQueries(Protocol):
    async def cursors(self) -> tuple[Cursor, ...]: ...

    async def register(
        self,
        *,
        channel: Channel,
        since_id: int,
        at: datetime,
    ) -> None: ...

    async def expire(
        self,
        *,
        source: Source,
        since_id: int,
    ) -> None: ...

    async def lock(
        self,
        *,
        source: Source,
    ) -> Cursor | None: ...

    async def snapshot(
        self,
        *,
        source: Source,
        ids: list[int],
    ) -> Snapshot: ...

    async def write(
        self,
        *,
        source: Source,
        messages: tuple[Message, ...],
        deleted: frozenset[int],
        revisions: dict[int, int],
        origin: Origin,
        at: datetime,
    ) -> None: ...

    async def advance(
        self,
        *,
        source: Source,
        before_id: int | None,
        state: State,
        at: datetime,
        revisit: bool,
    ) -> None: ...

    async def failure(
        self,
        *,
        source: Source,
        reason: str,
        retry_at: datetime,
        blocked: bool,
        at: datetime,
    ) -> None: ...

    async def disconnect(
        self,
        *,
        source: Source,
    ) -> None: ...

    async def interrupt(
        self,
        *,
        source: Source,
        at: datetime,
        reason: int,
    ) -> None: ...

    async def gaps(
        self,
        *,
        channels: list[int],
    ) -> tuple[Gap, ...]: ...

    async def pins(
        self,
        *,
        source: Source,
        values: dict[int, datetime | None] | None,
    ) -> None: ...

    async def messages(
        self,
        *,
        source: Source,
        before_id: int | None,
        limit: int,
        since_id: int,
    ) -> tuple[Message, ...]: ...
