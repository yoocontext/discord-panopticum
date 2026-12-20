from datetime import datetime
from typing import Protocol

from modules.discord.application.contracts.voice import (
    Frame,
    Room,
)


class IVoiceQueries(Protocol):
    async def registered(
        self,
        *,
        guild_id: int,
    ) -> frozenset[int]: ...

    async def record(
        self,
        *,
        frame: Frame,
        rooms: tuple[Room, ...],
        cutoff: datetime,
    ) -> None: ...
