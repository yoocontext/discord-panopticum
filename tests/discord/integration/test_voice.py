import asyncio
from datetime import (
    UTC,
    date,
    datetime,
    timedelta,
)
from typing import Literal
from unittest.mock import (
    AsyncMock,
    Mock,
)

import discord
import pytest
from dishka import (
    AsyncContainer,
    make_async_container,
)
from ioc.database import isolated
from ioc.discord_access import (
    NamedAccessProvider,
    SyntheticAccess,
    SyntheticAccessProvider,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from bootstrap.background.discord.voice import VoiceScheduler
from bootstrap.ioc.container import create_container
from bootstrap.ioc.providers.bootstrap.settings import SettingsProvider
from bootstrap.ioc.providers.modules.discord.access import DiscordAccessProvider
from bootstrap.ioc.providers.modules.discord.application.use_cases import (
    DiscordUseCasesProvider,
)
from bootstrap.ioc.providers.modules.discord.delivery.events import (
    DiscordEventsProvider,
)
from bootstrap.ioc.providers.modules.discord.infra.queries import (
    DiscordQueriesProvider,
)
from bootstrap.ioc.providers.modules.discord.infra.sdk import DiscordSdkProvider
from bootstrap.ioc.providers.modules.intelligence import IntelligenceProvider
from bootstrap.ioc.providers.seedwork.infra.alchemy import AlchemyProvider
from modules.discord.application.api import (
    Period,
    Source,
    StatisticsCm,
    StatisticsRs,
    StatisticsUc,
)
from modules.discord.application.contracts.history import Channel
from modules.discord.application.contracts.voice import (
    Frame,
    Participant,
    Room,
    VoiceAccess,
)
from modules.discord.application.interfaces.history_access import IHistoryAccess
from modules.discord.application.use_cases.voice import (
    VoiceCm,
    VoiceUc,
)
from modules.discord.delivery.api.v1.events.gateway import Bot
from modules.discord.infra.sdk.history import DiscordHistory

start = datetime(2019, 1, 1, 18, tzinfo=UTC)
a = Channel(
    source=Source(
        guild_id=10,
        channel_id=11,
    ),
    guild_name="sample",
    name="A",
    kind=2,
)
b = Channel(
    source=Source(
        guild_id=10,
        channel_id=12,
    ),
    guild_name="sample",
    name="B",
    kind=13,
)


def test_statistics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DISCORD__SOURCES", '{"10":[11,12]}')
    monkeypatch.setenv("DISCORD__READER_ID", "101")
    monkeypatch.setenv("DISCORD__RETENTION_DAYS", "36500")
    asyncio.run(
        isolated(
            monkeypatch=monkeypatch,
            scenario=_exercise,
        )
    )


async def _exercise(
    *,
    monkeypatch: pytest.MonkeyPatch,
    database: str,
) -> None:
    access = SyntheticAccess(
        bot={a.source, b.source},
        readers={101: {a.source, b.source}},
    )
    container = make_async_container(
        SettingsProvider(),
        AlchemyProvider(),
        DiscordAccessProvider(),
        DiscordUseCasesProvider(),
        DiscordQueriesProvider(),
        DiscordEventsProvider(),
        DiscordSdkProvider(),
        IntelligenceProvider(),
        SyntheticAccessProvider(),
        NamedAccessProvider(),
        context={
            IHistoryAccess: access,
            VoiceAccess: VoiceAccess(named_guilds=frozenset({10})),
        },
    )

    try:
        engine = await container.get(AsyncEngine)
        assert engine.url.database == database
        await _named(
            container=container,
            access=access,
        )
        await _counts(container=container)

    finally:
        await container.close()

    await _gateway(monkeypatch=monkeypatch)


async def _report(
    *,
    container: AsyncContainer,
    hour: int,
    named: bool,
) -> StatisticsRs:
    async with container() as request:
        stats = await request.get(StatisticsUc)
        period = Period(
            start=start + timedelta(hours=hour),
            end=start + timedelta(hours=hour + 1),
            timezone="Asia/Kolkata",
        )

        return await stats.act(
            command=StatisticsCm(
                guild_id=10,
                period=period,
                ranking=named,
            )
        )


async def _record(
    *,
    container: AsyncContainer,
    frame: Frame,
) -> None:
    async with container() as request:
        voice = await request.get(VoiceUc)
        await voice.act(command=VoiceCm(frame=frame))


async def _named(
    *,
    container: AsyncContainer,
    access: SyntheticAccess,
) -> None:
    second = Participant(
        user_id=2,
        nick="Sam",
    )
    bot = Participant(
        user_id=3,
        nick="Robot",
        bot=True,
    )

    for minute in (-10, 5, 15, 16, 20, 25, 30, 40, 55, 60):
        first = Participant(
            user_id=1,
            nick="Old" if minute < 20 else "Sam" if minute < 55 else None,
            global_name="Sam",
        )
        left = [bot]

        if minute < 15:
            left.append(first)

        if 5 <= minute < 25:
            left.append(second)

        frame = Frame(
            guild_id=10,
            at=start + timedelta(minutes=minute),
            named=True,
            rooms=(
                Room(
                    channel=a,
                    people=tuple(left),
                ),
                Room(
                    channel=b,
                    people=(first,) if 15 <= minute < 55 else (),
                ),
            ),
            updates=(first,),
            restart=minute in (-10, 40),
            member_count=120 if minute == 25 else None,
        )
        await _record(
            container=container,
            frame=frame,
        )
        await _record(
            container=container,
            frame=frame,
        )

    result = await _report(
        container=container,
        hour=0,
        named=True,
    )
    assert result.ranking is not None
    assert [(r.name, r.duration, r.active_days) for r in result.ranking] == [
        ("Sam", timedelta(minutes=45), 2),
        ("Sam", timedelta(minutes=20), 1),
    ]
    assert (
        result.population
        and result.population.total == 120
        and result.population.approximate
    )
    assert result.voice.peak == 2 and result.voice.current == 0
    assert result.named_observed == timedelta(minutes=50)
    assert result.ranking_incomplete
    engine = await container.get(AsyncEngine)

    async with engine.connect() as conn:
        assert (
            await conn.scalars(
                text("""
            SELECT new_nick FROM discord.guild_change
            WHERE user_id=1 ORDER BY observed_at
        """)
            )
        ).all() == ["Old", "Sam", None]
        assert (
            await conn.scalar(
                text("SELECT count(*) FROM discord.voice_occupancy")
            )
            == 0
        )

    access.readers[101].remove(b.source)
    result = await _report(
        container=container,
        hour=0,
        named=True,
    )
    assert result.ranking is not None
    assert [(r.user_id, r.duration) for r in result.ranking] == [
        (2, timedelta(minutes=20)),
        (1, timedelta(minutes=15)),
    ]
    access.readers[101].add(b.source)


async def _counts(
    *,
    container: AsyncContainer,
) -> None:
    for minute, total in ((120, 2), (130, 5), (150, 5), (160, 0), (180, 0)):
        await _record(
            container=container,
            frame=Frame(
                guild_id=10,
                at=start + timedelta(minutes=minute),
                rooms=(
                    Room(
                        channel=a,
                        total=total,
                    ),
                    Room(
                        channel=b,
                        total=99,
                        afk=True,
                    ),
                ),
                restart=minute in (120, 160),
            ),
        )

    result = await _report(
        container=container,
        hour=2,
        named=False,
    )
    assert result.voice.observed == timedelta(minutes=50)
    assert result.voice.peak == 5 and result.voice.average == 2.4
    assert result.voice.incomplete and result.ranking is None
    result = await _report(
        container=container,
        hour=2,
        named=True,
    )
    assert result.ranking == () and result.ranking_incomplete
    assert result.named_observed == timedelta()

    cases: tuple[tuple[Literal["day", "week", "month", "year"], int], ...] = (
        ("day", 23),
        ("week", 167),
        ("month", 743),
        ("year", 8760),
    )

    for unit, hours in cases:
        period = Period.calendar(
            day=date(2026, 3, 29),
            unit=unit,
            timezone="Europe/Berlin",
        )
        assert period.end - period.start == timedelta(hours=hours)


async def _gateway(
    *,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DISCORD__RETENTION_DAYS", "1")
    monkeypatch.setenv("DISCORD__SOURCES", '{"10":[11]}')
    container = create_container()

    try:
        client = await container.get(Bot)
        scheduler = await container.get(VoiceScheduler)
        guild = Mock(
            id=10,
            unavailable=False,
            afk_channel=None,
        )
        member = Mock(
            guild=guild,
            bot=False,
        )
        feed = Mock(
            spec=discord.VoiceChannel,
            id=11,
            members=[member, Mock(bot=True)],
            voice_states={1: None, 2: None},
        )
        guild.get_channel.return_value = feed
        monkeypatch.setattr(Bot, "get_guild", Mock(return_value=guild))
        monkeypatch.setattr(
            DiscordHistory, "channel", AsyncMock(return_value=a)
        )

        await client.on_ready()
        assert client.intents.voice_states and not bool(client.voice.ready)
        await scheduler.refresh()
        assert client.voice.ready
        await client.on_voice_state_update(
            member,
            Mock(channel=feed, mute=False),
            Mock(channel=feed, mute=True),
        )

        feed.members = []
        feed.voice_states = {}
        await client.on_voice_state_update(
            member, Mock(channel=feed), Mock(channel=None)
        )
        await client.on_disconnect()
        assert not bool(client.voice.ready)
        await client.on_resumed()
        await scheduler.refresh()

        engine = await container.get(AsyncEngine)

        async with engine.connect() as conn:
            assert (
                await conn.scalars(
                    text("""
                SELECT total FROM discord.voice_occupancy
                ORDER BY observed_from
            """)
                )
            ).all() == [1, 0, 0]

            for table in (
                "member",
                "guild_change",
                "voice_interval",
                "member_count",
            ):
                assert (
                    await conn.scalar(
                        text(f"SELECT count(*) FROM discord.{table}")
                    )
                    == 0
                )

        async with container() as request:
            stats = await request.get(StatisticsUc)

            with pytest.raises(PermissionError):
                await stats.act(
                    command=StatisticsCm(
                        guild_id=10,
                        period=Period.calendar(
                            day=date.today(),
                            unit="week",
                        ),
                        ranking=True,
                    )
                )

    finally:
        await container.close()
