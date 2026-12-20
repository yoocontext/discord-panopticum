import asyncio
from dataclasses import (
    dataclass,
    field,
)
from datetime import (
    UTC,
    datetime,
)

import discord
from dishka import AsyncContainer

from modules.discord.application.contracts.history import Channel
from modules.discord.application.contracts.voice import (
    Frame,
    Room,
)
from modules.discord.application.use_cases.voice import (
    VoiceCm,
    VoiceUc,
)


@dataclass(kw_only=True)
class VoiceHandler:
    container: AsyncContainer

    async def save(
        self,
        *,
        frame: Frame,
    ) -> None:
        async with self.container() as request:
            use_case = await request.get(VoiceUc)
            await use_case.act(command=VoiceCm(frame=frame))


@dataclass(kw_only=True)
class VoiceFeed:
    handler: VoiceHandler
    channels: dict[int, tuple[Channel, ...]] = field(
        default_factory=dict[int, tuple[Channel, ...]]
    )
    observed: dict[int, set[int]] = field(default_factory=dict[int, set[int]])
    generation: int = 0
    ready: bool = False
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def reset(self) -> None:
        self.generation += 1
        self.channels.clear()
        self.observed.clear()
        self.ready = False

    async def capture(
        self,
        *,
        guild: discord.Guild,
        maintenance: bool = False,
        member_count: int | None = None,
    ) -> None:
        if guild.unavailable or guild.id not in self.channels:
            return

        rooms: list[Room] = []

        for channel in self.channels[guild.id]:
            feed = guild.get_channel(channel.source.channel_id)

            if not isinstance(
                feed, (discord.VoiceChannel, discord.StageChannel)
            ):
                continue

            if feed == guild.afk_channel:
                rooms.append(
                    Room(
                        channel=channel,
                        afk=True,
                    )
                )

                continue

            members = feed.members

            if len(members) != len(feed.voice_states):
                continue

            rooms.append(
                Room(
                    channel=channel,
                    total=sum(not m.bot for m in members),
                )
            )

        generation = self.generation
        visible = {r.channel.source.channel_id for r in rooms if not r.afk}

        frame = Frame(
            guild_id=guild.id,
            at=datetime.now(UTC),
            rooms=tuple(rooms),
            restart=guild.id not in self.observed,
            maintenance=maintenance
            or bool(visible - self.observed.get(guild.id, set())),
            member_count=member_count,
        )

        self.observed[guild.id] = visible

        async with self._lock:
            if generation == self.generation:
                await self.handler.save(frame=frame)
