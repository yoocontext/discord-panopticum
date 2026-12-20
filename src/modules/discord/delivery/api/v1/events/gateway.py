import asyncio
import logging

import discord

from modules.discord.application.api import (
    ObserveCm,
    Source,
)
from modules.discord.application.contracts.sources import ReadingScope
from modules.discord.application.interfaces.history import IConnectionEvents
from modules.discord.delivery.api.v1.events.handlers.messages import (
    MessageHandler,
)
from modules.discord.delivery.api.v1.events.handlers.voice import VoiceFeed
from modules.discord.delivery.api.v1.events.mappers.messages import snapshot

logger = logging.getLogger(__name__)


class Bot(discord.Client):
    def __init__(
        self,
        *,
        scope: ReadingScope,
        schedule: IConnectionEvents,
        messages: MessageHandler,
        voice: VoiceFeed,
        content: bool,
        timeout: float,
    ) -> None:
        super().__init__(
            intents=discord.Intents(
                guilds=True,
                guild_messages=True,
                voice_states=True,
                message_content=content,
            ),
            member_cache_flags=discord.MemberCacheFlags(
                voice=True,
                joined=False,
            ),
            chunk_guilds_at_startup=False,
            max_messages=None,
            max_ratelimit_timeout=timeout,
        )

        self.voice = voice
        self.scope = scope
        self.schedule = schedule
        self.messages = messages
        self.connected = False
        self.interrupted = False
        self.pending: set[asyncio.Task[None]] = set()

    def is_ready(self) -> bool:
        # discord.py can keep its ready flag while reconnecting
        return self.connected and super().is_ready()

    async def on_ready(self) -> None:
        self.schedule.invalidate(lost=self.interrupted)
        self.interrupted = False
        self.voice.reset()
        self.connected = True

        logger.info(
            "Discord ready, %d configured sources", len(self.scope.sources)
        )

    async def on_disconnect(self) -> None:
        self.connected = False
        self.voice.reset()
        self.interrupted = True
        self.schedule.invalidate()

    async def on_resumed(self) -> None:
        self.voice.reset()
        self.connected = True
        self.interrupted = False
        self.schedule.invalidate()

    async def on_guild_remove(
        self,
        guild: discord.Guild,
    ) -> None:
        self.voice.reset()
        self.schedule.removed.add(guild.id)
        self.schedule.invalidate()

    async def on_guild_join(
        self,
        guild: discord.Guild,
    ) -> None:
        self.voice.ready = False
        self.schedule.removed.discard(guild.id)
        self.schedule.invalidate()

    async def on_guild_available(
        self,
        guild: discord.Guild,
    ) -> None:
        self.voice.ready = False
        self.schedule.invalidate()

    async def on_guild_unavailable(
        self,
        guild: discord.Guild,
    ) -> None:
        self.voice.reset()
        self.schedule.invalidate(lost=True)

    async def on_guild_channel_create(
        self,
        channel: discord.abc.GuildChannel,
    ) -> None:
        self.schedule.invalidate()

    async def on_thread_join(
        self,
        thread: discord.Thread,
    ) -> None:
        self.schedule.invalidate()

    async def on_thread_create(
        self,
        thread: discord.Thread,
    ) -> None:
        self.schedule.invalidate()

    async def on_guild_channel_update(
        self,
        before: discord.abc.GuildChannel,
        after: discord.abc.GuildChannel,
    ) -> None:
        if isinstance(after, (discord.VoiceChannel, discord.StageChannel)):
            self.voice.ready = False
            self.voice.channels.pop(after.guild.id, None)
            self.voice.observed.pop(after.guild.id, None)
            self.voice.generation += 1

        self.schedule.invalidate()

    async def on_thread_update(
        self,
        before: discord.Thread,
        after: discord.Thread,
    ) -> None:
        self.schedule.invalidate()

    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if not self.connected or member.bot or before.channel == after.channel:
            return

        changed = {c.id for c in (before.channel, after.channel) if c}
        channels = self.voice.channels.get(member.guild.id, ())

        if any(c.source.channel_id in changed for c in channels):
            await self.voice.capture(guild=member.guild)

    async def on_guild_update(
        self,
        before: discord.Guild,
        after: discord.Guild,
    ) -> None:
        if self.connected and before.afk_channel != after.afk_channel:
            await self.voice.capture(guild=after)

    async def on_message(
        self,
        message: discord.Message,
    ) -> None:
        if message.guild is None:
            return

        source = Source(
            guild_id=message.guild.id,
            channel_id=message.channel.id,
        )

        if source not in self.scope.sources:
            return

        item = snapshot(
            item=message,
            content=self.intents.message_content,
        )

        if item:
            await self._send(
                command=ObserveCm(
                    source=source,
                    message=item,
                )
            )

    async def on_raw_message_edit(
        self,
        payload: discord.RawMessageUpdateEvent,
    ) -> None:
        if payload.guild_id is None:
            return

        if not {"content", "attachments", "edited_timestamp"}.intersection(
            payload.data,
        ):
            return

        await self._send(
            command=ObserveCm(
                source=Source(
                    guild_id=payload.guild_id,
                    channel_id=payload.channel_id,
                ),
                refresh_id=payload.message_id,
            )
        )

    async def on_raw_message_delete(
        self,
        payload: discord.RawMessageDeleteEvent,
    ) -> None:
        if payload.guild_id is not None:
            await self._send(
                command=ObserveCm(
                    source=Source(
                        guild_id=payload.guild_id,
                        channel_id=payload.channel_id,
                    ),
                    deleted=frozenset({payload.message_id}),
                )
            )

    async def on_raw_bulk_message_delete(
        self,
        payload: discord.RawBulkMessageDeleteEvent,
    ) -> None:
        if payload.guild_id is not None:
            await self._send(
                command=ObserveCm(
                    source=Source(
                        guild_id=payload.guild_id,
                        channel_id=payload.channel_id,
                    ),
                    deleted=frozenset(payload.message_ids),
                )
            )

    async def on_guild_channel_pins_update(
        self,
        channel: discord.abc.GuildChannel | discord.Thread,
        last_pin: object,
    ) -> None:
        await self._send(
            command=ObserveCm(
                source=Source(
                    guild_id=channel.guild.id,
                    channel_id=channel.id,
                ),
                pins=True,
            )
        )

    async def _send(
        self,
        *,
        command: ObserveCm,
    ) -> None:
        if command.source not in self.scope.sources or self.is_closed():
            return

        task = asyncio.create_task(self.messages.observe(command=command))
        self.pending.add(task)

        try:
            await task

        finally:
            self.pending.discard(task)

    async def on_error(
        self,
        event_method: str,
        *args: object,
        **kwargs: object,
    ) -> None:
        self.voice.reset()
        self.schedule.invalidate(lost=True)
        logger.error(
            "Discord handler failed (%s), resync pending", event_method
        )
