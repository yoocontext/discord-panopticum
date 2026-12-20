from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.contracts.sources import ReadingScope
from modules.discord.application.contracts.voice import (
    Frame,
    VoiceAccess,
)
from modules.discord.application.interfaces.queries.history import (
    IHistoryQueries,
)
from modules.discord.application.interfaces.queries.voice import IVoiceQueries
from modules.discord.application.services.schedule import Policy
from seedwork.application.command import BaseCm
from seedwork.application.use_case import BaseUc


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class VoiceCm(BaseCm):
    frame: Frame


@dataclass(kw_only=True)
class VoiceUc(BaseUc[VoiceCm, None]):
    _session: AsyncSession
    _queries: IVoiceQueries
    _history: IHistoryQueries
    _scope: ReadingScope
    _access: VoiceAccess
    _policy: Policy

    async def act(
        self,
        *,
        command: VoiceCm,
    ) -> None:
        frame = command.frame
        days = self._policy.retention_days

        if not days or not self._scope.reader_id:
            return

        if frame.named and frame.guild_id not in self._access.named_guilds:
            raise PermissionError("Named observation disabled")

        rooms = tuple(
            r
            for r in frame.rooms
            if not r.afk
            and r.channel.source.guild_id == frame.guild_id
            and r.channel.source in self._scope.sources
        )

        async with self._session.begin():
            if rooms and (frame.maintenance or frame.restart):
                existing = await self._queries.registered(
                    guild_id=frame.guild_id
                )

                for room in rooms:
                    if room.channel.source.channel_id not in existing:
                        await self._history.register(
                            channel=room.channel,
                            since_id=self._policy.since_id(at=frame.at),
                            at=frame.at,
                        )

            await self._queries.record(
                frame=frame,
                rooms=rooms,
                cutoff=frame.at - timedelta(days=days),
            )
