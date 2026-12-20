import asyncio
from dataclasses import (
    dataclass,
    field,
)
from datetime import (
    UTC,
    date,
    datetime,
)

import discord
from dishka import AsyncContainer

from modules.discord.application.contracts.history import Channel
from modules.discord.application.contracts.voice import Frame
from modules.discord.application.interfaces.history import (
    IHistory,
    UnavailableError,
)
from modules.discord.application.use_cases.voice import (
    VoiceCm,
    VoiceUc,
)
from modules.discord.infra.sdk.client import Bot
from modules.discord.infra.sdk.history import translate_errors


@dataclass(kw_only=True)
class VoiceSink:
    container: AsyncContainer

    async def __call__(
        self,
        frame: Frame,
    ) -> None:
        async with self.container() as request:
            use_case = await request.get(VoiceUc)
            await use_case.act(command=VoiceCm(frame=frame))


@dataclass(kw_only=True)
class VoiceScheduler:
    client: Bot
    history: IHistory
    interval: float
    idle: float
    measured: dict[int, date] = field(default_factory=dict[int, date])

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        due = loop.time()

        while True:
            if self.history.status().ready and (
                not self.client.voice.ready or loop.time() >= due
            ):
                await self.refresh()
                due = loop.time() + self.interval

            await asyncio.sleep(self.idle)

    async def refresh(self) -> None:
        voice = self.client.voice
        generation = voice.generation

        for key in {s.guild_id for s in self.client.scope.sources}:
            guild = self.client.get_guild(key)

            if guild is None or guild.unavailable:
                continue

            channels = await self._channels(guild=guild)
            total = await self._population(guild=guild) if voice.ready else None

            if generation != voice.generation:
                return

            voice.channels[key] = channels
            await voice.capture(
                guild=guild,
                maintenance=True,
                member_count=total,
            )

        if generation == voice.generation:
            voice.ready = True

    async def _channels(
        self,
        *,
        guild: discord.Guild,
    ) -> tuple[Channel, ...]:
        reader = self.client.scope.reader_id
        channels: list[Channel] = []

        if reader is None:
            return ()

        for source in self.client.scope.sources:
            if source.guild_id != guild.id or not isinstance(
                guild.get_channel(source.channel_id),
                (discord.VoiceChannel, discord.StageChannel),
            ):
                continue

            try:
                channel = await self.history.channel(
                    source=source,
                    reader_id=reader,
                )

            except UnavailableError:
                continue

            channels.append(channel)

        return tuple(channels)

    async def _population(
        self,
        *,
        guild: discord.Guild,
    ) -> int | None:
        today = datetime.now(UTC).date()
        reader = self.client.scope.reader_id

        if reader is None or self.measured.get(guild.id) == today:
            return None

        for source in self.client.scope.sources:
            if source.guild_id != guild.id:
                continue

            try:
                await self.history.channel(
                    source=source,
                    reader_id=reader,
                )

                with translate_errors():
                    snapshot = await self.client.fetch_guild(
                        guild.id, with_counts=True
                    )

            except UnavailableError:
                continue

            self.measured[guild.id] = today

            return snapshot.approximate_member_count

        return None
