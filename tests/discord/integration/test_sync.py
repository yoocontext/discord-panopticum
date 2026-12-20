import asyncio
from collections.abc import AsyncIterator
from datetime import (
    UTC,
    datetime,
)
from typing import (
    Any,
    cast,
)
from unittest.mock import Mock

import discord
import pytest
from dishka import AsyncContainer
from ioc.database import isolated
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
)

from bootstrap.ioc.container import create_container
from modules.discord.application.api import (
    DiagnosticsCm,
    DiagnosticsUc,
    Period,
    ReadHistoryCm,
    ReadHistoryUc,
    Source,
    StatisticsCm,
    StatisticsUc,
    SyncCm,
    SyncUc,
)
from modules.discord.application.contracts.history import (
    Channel,
    Message,
    Origin,
    State,
)
from modules.discord.application.interfaces.history import UnavailableError
from modules.discord.application.interfaces.history_access import HistoryGrants
from modules.discord.application.interfaces.queries.history import (
    IHistoryQueries,
)
from modules.discord.application.services.projection import Projection
from modules.discord.application.services.schedule import Schedule
from modules.discord.delivery.api.v1.events.gateway import Bot
from modules.discord.infra.sdk.history import DiscordHistory

from .history import (
    gallery,
    lobby,
)


def test_recovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DISCORD__SOURCES", '{"10":[11],"20":[21]}')
    monkeypatch.setenv("DISCORD__READER_ID", "101")
    monkeypatch.setenv("DISCORD__ENABLED", "false")
    monkeypatch.setenv("DISCORD__MESSAGE_CONTENT", "true")
    monkeypatch.setenv("DISCORD__RETENTION_DAYS", "36500")
    asyncio.run(isolated(monkeypatch=monkeypatch, scenario=_exercise))


def _message(
    *,
    channel: int,
    key: int,
    edited: bool = False,
) -> discord.Message:
    data: dict[str, Any] = {
        "id": str(key),
        "type": 0,
        "content": "edited" if edited else f"v{key}",
        "edited_timestamp": "2026-01-01T00:00:00+00:00" if edited else None,
        "attachments": []
        if edited or key not in (250, 251)
        else [
            {
                "id": "400",
                "filename": "x.png",
                "size": 20,
                "content_type": "image/png",
                "url": "https://example.invalid/file",
                "proxy_url": "unused",
            }
        ],
    }

    state = Mock()
    target = Mock(
        id=channel,
        guild=Mock(id=10),
    )
    item = discord.Message(
        state=state,
        channel=target,
        data=cast(Any, data),
    )
    item.author = Mock(id=101)

    return item


class Transport:
    def __init__(self) -> None:
        self.calls: list[tuple[int, int | None]] = []
        self.started = asyncio.Event()
        self.resume = asyncio.Event()
        self.denied = False
        self.limited = False
        self.revoke = False

    async def current(
        self,
        *,
        sources: frozenset[Source],
        reader_id: int,
    ) -> HistoryGrants:
        return HistoryGrants(
            bot=sources,
            reader=frozenset() if self.denied else sources,
        )

    async def channel(
        self,
        *,
        source: Source,
        reader_id: int,
    ) -> Channel:
        if self.denied:
            raise UnavailableError(reason="forbidden")

        if source == gallery:
            return Channel(
                source=source,
                guild_name="test",
                name="post",
                kind=11,
                parent_id=20,
                forum="forum",
                tags=((402, "tag"),),
            )

        return Channel(
            source=source,
            guild_name="test",
            name="feed",
            kind=0,
        )

    async def history(
        self,
        *,
        limit: int,
        before: discord.Object | None,
        oldest_first: bool,
    ) -> AsyncIterator[discord.Message]:
        if self.limited:
            raise discord.RateLimited(60)

        if not self.calls:
            self.started.set()
            await self.resume.wait()

        if self.revoke:
            self.denied = True

        channel = self.target
        upper = before.id if before else None
        self.calls.append((channel, upper))
        start = upper or (252 if channel == 11 else 3)

        for key in range(start - 1, max(0, start - limit - 1), -1):
            yield _message(
                channel=channel,
                key=key,
            )

    def feed(
        self,
        channel_id: int,
        *,
        guild_id: int,
    ) -> "Transport":
        self.target = channel_id

        return self

    async def pins(
        self,
        *,
        limit: None,
    ) -> AsyncIterator[discord.Message]:
        yield _message(
            channel=self.target,
            key=1,
        )

    async def fetch_message(
        self,
        message_id: int,
    ) -> discord.Message:
        return _message(
            channel=self.target,
            key=message_id,
            edited=True,
        )


async def _step(
    *,
    container: AsyncContainer,
) -> bool:
    async with container() as request:
        uc = await request.get(SyncUc)

        return (await uc.act(command=SyncCm())).worked


async def _exercise(
    *,
    monkeypatch: pytest.MonkeyPatch,
    database: str,
) -> None:
    transport = Transport()
    monkeypatch.setattr(DiscordHistory, "channel", transport.channel)
    monkeypatch.setattr(DiscordHistory, "current", transport.current)
    monkeypatch.setattr(Bot, "get_partial_messageable", transport.feed)
    monkeypatch.setattr(Bot, "is_ready", Mock(return_value=True))
    container = create_container()

    try:
        engine = await container.get(AsyncEngine)
        assert engine.url.database == database
        client = await container.get(Bot)
        await client.on_ready()
        task = asyncio.create_task(_step(container=container))

        async with asyncio.timeout(5):
            await asyncio.wait(
                [task, asyncio.create_task(transport.started.wait())],
                return_when=asyncio.FIRST_COMPLETED,
            )

            if task.done():
                await task

            assert transport.started.is_set()
            await client.on_message(
                _message(
                    channel=11,
                    key=251,
                )
            )

            edit = discord.RawMessageUpdateEvent(
                cast(
                    Any,
                    {
                        "guild_id": "10",
                        "channel_id": "11",
                        "id": "251",
                        "content": "edited",
                    },
                ),
                _message(
                    channel=11,
                    key=251,
                    edited=True,
                ),
            )

            await client.on_raw_message_edit(edit)
            transport.resume.set()
            assert await task

        assert await _step(container=container)
        assert transport.calls == [(11, None), (21, None)]

    finally:
        await container.close()

    container = create_container()

    try:
        client = await container.get(Bot)
        await client.on_ready()

        for _ in range(16):
            if not await _step(container=container):
                break

        assert transport.calls[2] == (11, 152)
        assert (11, 52) in transport.calls
        await _check_data(container=container)
        await _check_projection(container=container)
        await _check_delete(
            container=container,
            client=client,
        )
        await _check_failure(
            container=container,
            transport=transport,
        )

    finally:
        await container.close()


async def _check_data(
    *,
    container: AsyncContainer,
) -> None:
    engine = await container.get(AsyncEngine)

    async with engine.connect() as conn:
        assert (
            await conn.scalar(text("SELECT tag_id FROM discord.thread_tag"))
            == 402
        )

        assert (
            await conn.scalar(
                text("SELECT count(*) FROM discord.message WHERE channel_id=11")
            )
            == 251
        )

        assert (
            await conn.scalar(
                text("SELECT count(*) FROM discord.message_change")
            )
            == 1
        )

        assert (
            await conn.scalar(text("SELECT count(*) FROM discord.message_pin"))
            == 2
        )

    async with container() as request:
        stats = await request.get(StatisticsUc)
        report = await stats.act(
            command=StatisticsCm(
                guild_id=10,
                period=Period.calendar(
                    day=datetime(2015, 1, 1, tzinfo=UTC).date(), unit="day"
                ),
            )
        )

        assert report.messages == 251 and report.files == 1
        assert report.activity[0].channel_id == 11

        read = await request.get(ReadHistoryUc)
        page = await read.act(
            command=ReadHistoryCm(
                source=lobby,
                limit=2,
            )
        )
        assert page.messages[0].content == "edited"
        assert page.messages[0].attachments == ()
        assert page.messages[1].attachments
        assert page.messages[1].attachments[0].filename == "x.png"

        older = await read.act(
            command=ReadHistoryCm(
                source=lobby,
                before_id=250,
            )
        )
        assert older.messages[0].message_id == 249

        opened = await read.act(
            command=ReadHistoryCm(
                source=lobby,
                message_id=250,
                attachment_id=400,
            )
        )

        assert opened.jump_url == "https://discord.com/channels/10/11/250"
        assert opened.attachment_url is None
        diagnostics = await request.get(DiagnosticsUc)
        status = await diagnostics.act(command=DiagnosticsCm())
        assert len(status.gaps) == 2

        progress = status.progress[
            Source(
                guild_id=10,
                channel_id=11,
            )
        ]

        assert progress.pages == 5
        assert progress.messages == 402
        assert progress.last_page_at is not None
        assert all(g.until_at for g in status.gaps)
        assert all(c.state == State.DONE for c in status.channels)


async def _check_delete(
    *,
    container: AsyncContainer,
    client: Bot,
) -> None:
    event = discord.RawBulkMessageDeleteEvent(
        cast(
            Any,
            {
                "guild_id": "10",
                "channel_id": "11",
                "ids": ["250", "252"],
            },
        )
    )

    await client.on_raw_bulk_message_delete(event)
    await client.on_raw_bulk_message_delete(event)
    await client.on_message(
        _message(
            channel=11,
            key=252,
        )
    )
    client.schedule.invalidate(lost=True)

    for _ in range(12):
        if not await _step(container=container):
            break

    engine = await container.get(AsyncEngine)

    async with engine.connect() as conn:
        assert (
            await conn.scalar(
                text(
                    "SELECT count(*) FROM discord.message "
                    "WHERE message_id IN (250,252)"
                )
            )
            == 0
        )

        assert (
            await conn.scalar(text("SELECT count(*) FROM discord.attachment"))
            == 0
        )

        assert (
            await conn.scalar(
                text("SELECT count(*) FROM discord.message_change WHERE kind=2")
            )
            == 2
        )


async def _check_failure(
    *,
    container: AsyncContainer,
    transport: Transport,
) -> None:
    schedule = await container.get(Schedule)
    schedule.invalidate(lost=True)
    transport.limited = True
    assert await _step(container=container)
    engine = await container.get(AsyncEngine)

    async with engine.connect() as conn:
        retry = await conn.scalar(
            text(
                "SELECT next_attempt_at FROM discord.channel_sync "
                "WHERE before_id IS NULL AND last_error='rate_limit'"
            )
        )

        assert retry and retry > datetime.now(UTC)

    async with container() as request:
        diagnostics = await request.get(DiagnosticsUc)
        status = await diagnostics.act(command=DiagnosticsCm())

        assert sum(p.rate_limits for p in status.progress.values()) == 1
        assert retry in status.retries.values()

    transport.limited = False
    transport.revoke = True
    assert await _step(container=container)
    assert transport.denied

    async with engine.connect() as conn:
        assert (
            await conn.scalar(
                text(
                    "SELECT count(*) FROM discord.channel_sync "
                    "WHERE before_id IS NULL AND last_error='forbidden' "
                    "AND state=3"
                )
            )
            == 1
        )

    async with container() as request:
        read = await request.get(ReadHistoryUc)
        assert not (
            await read.act(command=ReadHistoryCm(source=gallery))
        ).messages

    schedule.removed.update({10, 20})
    await _step(container=container)

    async with engine.connect() as conn:
        for table in (
            "guild",
            "channel_sync",
            "message_change",
            "sync_gap",
            "thread_tag",
            "forum_tag",
        ):
            assert (
                await conn.scalar(text(f"SELECT count(*) FROM discord.{table}"))
                == 0
            )


async def _check_projection(
    *,
    container: AsyncContainer,
) -> None:
    async with container() as request:
        session = await request.get(AsyncSession)
        queries = await request.get(IHistoryQueries)
        projection = await request.get(Projection)
        await queries.lock(source=lobby)
        now = datetime.now(UTC)

        result = await projection.apply(
            source=lobby,
            since_id=1,
            origin=Origin.HISTORY,
            at=now,
            messages=(
                Message(
                    message_id=250,
                    author_id=101,
                    content=None,
                    attachments=None,
                ),
                Message(
                    message_id=249,
                    author_id=101,
                    content="conflict",
                ),
                Message(
                    message_id=248,
                    author_id=101,
                    content="",
                    edited_at=now,
                ),
            ),
            deleted=frozenset(),
        )

        assert result.changed == {248}
        assert result.ambiguous == {249}
        current = await queries.snapshot(
            source=lobby,
            ids=[248, 249, 250],
        )
        assert current.messages[250].attachments
        assert current.messages[249].content == "v249"
        assert current.messages[248].content == ""
        await queries.expire(
            source=lobby,
            since_id=251,
        )
        assert not (
            await queries.snapshot(
                source=lobby,
                ids=[250],
            )
        ).messages
        await session.rollback()
