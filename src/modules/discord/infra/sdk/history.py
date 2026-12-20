from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from typing import Protocol

import discord
from aiohttp import ClientError

from modules.discord.application.contracts.history import (
    Channel,
    Message,
    Page,
)
from modules.discord.application.contracts.sources import Source
from modules.discord.application.interfaces.history import (
    Connection,
    Original,
    UnavailableError,
)
from modules.discord.application.interfaces.history_access import HistoryGrants

type Feed = (
    discord.TextChannel
    | discord.VoiceChannel
    | discord.StageChannel
    | discord.Thread
)


@contextmanager
def translate_errors() -> Generator[None]:
    try:
        yield

    except discord.RateLimited as exc:
        raise UnavailableError(
            reason="rate_limit",
            delay=exc.retry_after,
        ) from exc

    except discord.Forbidden as exc:
        raise UnavailableError(reason="forbidden") from exc

    except discord.NotFound as exc:
        raise UnavailableError(reason="missing") from exc

    except (discord.DiscordException, ClientError, OSError) as exc:
        raise UnavailableError(reason=type(exc).__name__) from exc


async def allowed(
    *,
    channel: Feed,
    member: discord.Member,
) -> bool:
    permissions = channel.permissions_for(member)

    if not (permissions.view_channel and permissions.read_message_history):
        return False

    if isinstance(channel, (discord.VoiceChannel, discord.StageChannel)):
        return permissions.connect

    if isinstance(channel, discord.Thread) and channel.is_private():
        if not permissions.manage_threads:
            await channel.fetch_member(member.id)

    return True


class MessageMapper(Protocol):
    def __call__(
        self,
        *,
        item: discord.Message,
        content: bool,
    ) -> Message | None: ...


@dataclass(kw_only=True)
class DiscordHistory:
    client: discord.Client
    snapshot: MessageMapper

    async def member_count(
        self,
        *,
        guild_id: int,
    ) -> int | None:
        with translate_errors():
            guild = await self.client.fetch_guild(
                guild_id,
                with_counts=True,
            )

        return guild.approximate_member_count

    def status(self) -> Connection:
        latency = self.client.latency

        return Connection(
            ready=self.client.is_ready(),
            latency=latency if isfinite(latency) else None,
            intents=self.client.intents.value,
            content=self.client.intents.message_content,
        )

    async def current(
        self,
        *,
        reader_id: int,
        sources: frozenset[Source],
    ) -> HistoryGrants:
        grouped: dict[int, list[Source]] = {}

        for source in sources:
            grouped.setdefault(source.guild_id, []).append(source)

        confirmed: set[Source] = set()

        for guild_id, candidates in grouped.items():
            try:
                guild = self._guild(guild_id=guild_id)

                with translate_errors():
                    channels = {c.id: c for c in await guild.fetch_channels()}
                    bot = await guild.fetch_member(guild.me.id)
                    reader = await guild.fetch_member(reader_id)

            except UnavailableError:
                continue

            for source in candidates:
                try:
                    await self._readable_feed(
                        source=source,
                        channel=channels.get(source.channel_id),
                        bot=bot,
                        reader=reader,
                    )

                except UnavailableError:
                    continue

                confirmed.add(source)

        return HistoryGrants(
            bot=frozenset(confirmed),
            reader=frozenset(confirmed),
        )

    def _guild(
        self,
        *,
        guild_id: int,
    ) -> discord.Guild:
        guild = self.client.get_guild(guild_id)

        if not self.client.is_ready() or guild is None or guild.unavailable:
            raise UnavailableError(reason="offline")

        return guild

    async def _readable_feed(
        self,
        *,
        source: Source,
        channel: discord.abc.GuildChannel | None,
        bot: discord.Member,
        reader: discord.Member,
    ) -> Feed:
        with translate_errors():
            # guild channel listings exclude threads
            feed = channel or await self.client.fetch_channel(source.channel_id)

            if (
                not isinstance(
                    feed,
                    (
                        discord.TextChannel,
                        discord.Thread,
                        discord.VoiceChannel,
                        discord.StageChannel,
                    ),
                )
                or feed.guild.id != source.guild_id
            ):
                raise UnavailableError(reason="invalid_source")

            for member in (bot, reader):
                if not await allowed(
                    channel=feed,
                    member=member,
                ):
                    raise UnavailableError(reason="forbidden")

        return feed

    async def channel(
        self,
        *,
        source: Source,
        reader_id: int,
    ) -> Channel:
        guild = self._guild(guild_id=source.guild_id)

        with translate_errors():
            bot = await guild.fetch_member(guild.me.id)
            reader = await guild.fetch_member(reader_id)

        feed = await self._readable_feed(
            source=source,
            channel=None,
            bot=bot,
            reader=reader,
        )

        thread = feed if isinstance(feed, discord.Thread) else None
        parent = thread.parent if thread else None
        forum = parent if isinstance(parent, discord.ForumChannel) else None

        return Channel(
            source=source,
            guild_name=guild.name,
            name=feed.name,
            kind=feed.type.value,
            parent_id=thread.parent_id if thread else feed.category_id,
            forum=forum.name if forum else None,
            tags=tuple((t.id, t.name) for t in thread.applied_tags)
            if thread and forum
            else (),
        )

    def _feed(
        self,
        *,
        source: Source,
    ) -> discord.PartialMessageable:
        return self.client.get_partial_messageable(
            source.channel_id,
            guild_id=source.guild_id,
        )

    async def page(
        self,
        *,
        source: Source,
        before_id: int | None,
    ) -> Page:
        before = discord.Object(id=before_id) if before_id else None

        with translate_errors():
            items = [
                m
                async for m in self._feed(source=source).history(
                    limit=100,
                    before=before,
                    oldest_first=False,
                )
            ]

        return Page(
            ids=tuple(m.id for m in items),
            messages=tuple(
                msg
                for m in items
                if (
                    msg := self.snapshot(
                        item=m,
                        content=self.client.intents.message_content,
                    )
                )
                is not None
            ),
        )

    async def original(
        self,
        *,
        source: Source,
        message_id: int,
        attachment_id: int | None = None,
    ) -> Original | None:
        feed = self._feed(source=source)

        with translate_errors():
            try:
                item = await feed.fetch_message(message_id)

            except discord.NotFound as exc:
                if exc.code == 10008:
                    return None

                raise

        message = self.snapshot(
            item=item,
            content=self.client.intents.message_content,
        )

        if message is None:
            raise UnavailableError(reason="unsupported")

        url = next(
            (a.url for a in item.attachments if a.id == attachment_id), None
        )

        return Original(
            message=message,
            jump_url=item.jump_url,
            attachment_url=url if message.content is not None else None,
        )

    async def media(
        self,
        *,
        source: Source,
        message_id: int,
        attachment_id: int,
        size: int,
    ) -> bytes | None:
        with translate_errors():
            item = await self._feed(source=source).fetch_message(message_id)

            for file in item.attachments:
                if file.id == attachment_id and file.size == size:
                    data = await file.read()

                    return data if len(data) == size else None

        return None

    async def pins(
        self,
        *,
        source: Source,
    ) -> dict[int, datetime | None]:
        with translate_errors():
            return {
                m.id: m.pinned_at
                async for m in self._feed(source=source).pins(limit=None)
            }
