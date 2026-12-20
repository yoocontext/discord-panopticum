import asyncio
from dataclasses import replace
from datetime import (
    UTC,
    datetime,
)
from typing import Any
from unittest.mock import AsyncMock, Mock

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
    Message,
    Period,
    Record,
    Source,
)
from modules.discord.application.interfaces.history_access import HistoryGrants
from modules.discord.infra.sdk.history import DiscordHistory
from modules.intelligence.application.api import BuildCm, BuildUc
from modules.intelligence.application.contracts.analytics import (
    Overview,
    Publication,
)
from modules.intelligence.application.contracts.embedding import Profile
from modules.intelligence.application.contracts.selection import Point
from modules.intelligence.application.interfaces.queries.analytics import (
    IAnalytics,
)
from modules.intelligence.application.interfaces.queries.excerpts import (
    IExcerpts,
)
from modules.intelligence.application.interfaces.queries.months import IMonths
from modules.intelligence.application.services.geometry import clusters
from modules.intelligence.application.use_cases import analytics as reporting
from modules.intelligence.application.use_cases import build as worker
from modules.mcp.delivery.api.v1.http.handlers import Handlers, definitions


def year() -> list[Point]:
    rows: list[Point] = []

    for month in range(1, 13):
        for topic, phrase in enumerate(
            (
                "собираем команду на клановый турнир",
                "обсуждаем новую модель игрового движка",
                "ок",
                "закрытая встреча участников совета",
            )
        ):
            if topic == 0 and month in (5, 6, 7):
                continue

            for i in range(1 if topic >= 2 else 4):
                at = datetime(2025, month, 1, topic, i, tzinfo=UTC)
                message_id = (int(at.timestamp() * 1000) - 1420070400000) << 22

                rows.append(
                    Point(
                        record=Record(
                            source=Source(
                                guild_id=10,
                                channel_id=12 if topic == 3 else 11,
                            ),
                            message=Message(
                                message_id=message_id,
                                author_id=i + 1,
                                content=f"{phrase} {message_id}"
                                if topic != 2
                                else phrase,
                            ),
                        ),
                        stamp=b"",
                        vector=tuple(float(j == topic) for j in range(4)),
                    )
                )

    return rows


def test_year_baseline() -> None:
    public = [p for p in year() if p.record.source.channel_id == 11]
    assert len(public) == 96
    assert len({p.record.message.author_id for p in public}) == 4

    for month, expected in ((1, [4, 4]), (6, []), (8, [4, 4])):
        window = [p for p in public if p.at.month == month]
        assert sorted(map(len, clusters(points=window).values())) == expected


async def seed_year(
    *,
    engine: AsyncEngine,
) -> None:
    async with engine.begin() as conn:
        for stmt in """
            INSERT INTO discord.guild VALUES (10,'test',1);
            INSERT INTO discord.channel(channel_id,guild_id,kind)
                VALUES (11,10,0),(12,10,0);
            INSERT INTO discord.member(guild_id,user_id,nick) VALUES (10,1,
                'pilot');
            INSERT INTO discord.channel_sync
                (channel_id,since_id,state,verified_at)
                VALUES (11,1,2,now());
            INSERT INTO discord.sync_gap
                (guild_id,channel_id,from_at,until_at,reason,scope)
                VALUES (10,11,'2025-02-02 UTC','2025-02-03 UTC',1,1)
        """.split(";"):
            await conn.execute(text(stmt))

        await conn.execute(
            text("""
            INSERT INTO discord.message
                (channel_id,message_id,author_id,first_seen_at,kind,
                    first_source,content)
                VALUES (:channel,:id,:author,now(),0,1,:content)
            """),
            [
                dict(
                    channel=p.record.source.channel_id,
                    id=p.id,
                    author=p.record.message.author_id,
                    content=p.record.message.content,
                )
                for p in year()
            ],
        )


def test_publication(monkeypatch: pytest.MonkeyPatch) -> None:
    asyncio.run(
        isolated(
            monkeypatch=monkeypatch,
            scenario=_publication,
        )
    )


async def _publication(
    *,
    monkeypatch: pytest.MonkeyPatch,
    database: str,
) -> None:
    monkeypatch.setenv("DISCORD__SOURCES", '{"10":[11,12]}')
    monkeypatch.setenv("MCP__SOURCES", '{"10":[11,12]}')
    monkeypatch.setenv("DISCORD__READER_ID", "101")
    monkeypatch.setenv("DISCORD__RETENTION_DAYS", "36500")
    monkeypatch.setenv("ANALYTICS__DAYS", "366")
    monkeypatch.setenv("ANALYTICS__BATCH", "200")
    monkeypatch.setenv("ANALYTICS__ENABLED", "true")
    clock = Mock()
    clock.now.return_value = datetime(2026, 1, 1, tzinfo=UTC)
    monkeypatch.setattr(reporting, "datetime", clock)
    monkeypatch.setattr(worker, "datetime", clock)
    container = create_container()

    try:
        engine = await container.get(AsyncEngine)
        assert engine.url.database == database
        await seed_year(engine=engine)
        profile = await container.get(Profile)

        async with engine.begin() as conn:
            await conn.execute(
                text("""
                INSERT INTO intelligence.embedding
                    (channel_id,message_id,version,profile,embedding)
                SELECT channel_id,message_id,
                    sha256(convert_to(content,'UTF8')),:profile,
                    array_fill(1::real,ARRAY[768])::vector
                FROM discord.message WHERE author_id=1
            """),
                dict(profile=profile.text_key),
            )

        sources = frozenset(p.record.source for p in year())
        scope = Publication(
            guild_id=10,
            sources=sources,
            profile="a",
        )

        async with container() as request:
            store = await request.get(IAnalytics)
            build = await store.register(publication=scope)
            assert build == await store.register(publication=scope)
            public = frozenset(s for s in sources if s.channel_id == 11)

            for changed in (
                replace(scope, sources=public),
                replace(scope, profile="b"),
                replace(scope, algorithm="v2"),
            ):
                assert await store.find(publication=changed) is None

        grants = HistoryGrants(
            bot=sources,
            reader=public,
        )
        monkeypatch.setattr(
            DiscordHistory, "current", AsyncMock(return_value=grants)
        )

        await _disabled_personal(container=container)

        for expected in (200, 166, 0):
            async with container() as request:
                job = await request.get(BuildUc)
                result = await job.act(command=BuildCm(guild_id=10))
                assert result.processed == expected

        async with engine.connect() as conn:
            row = (
                await conn.execute(
                    text("""
                SELECT sum(messages),sum(texts),sum(indexed),
                    (sum(vector_sum)::real[])[1]
                FROM intelligence.activity
            """)
                )
            ).one()
            assert tuple(row) == (96, 96, 33, 33)
            catalogue = await conn.execute(
                text("""
                SELECT kind,discussions FROM intelligence.topic
                ORDER BY discussions
            """)
            )
            assert catalogue.all() == [("recurring", 9), ("recurring", 12)]
            assert (
                await conn.scalar(
                    text("""
                SELECT count(*) FROM intelligence.discussion WHERE topic IS NULL
            """)
                )
                == 12
            )
            coverage = await conn.execute(
                text("""
                SELECT synced,gap FROM intelligence.day_coverage
                WHERE day BETWEEN '2025-02-02' AND '2025-02-03'
                ORDER BY day
            """)
            )
            assert coverage.all() == [(True, True), (True, False)]

        async with container() as request:
            handler = await request.get(Handlers)
            data = await handler.call(
                name="analytics_status",
                arguments=dict(
                    items=[
                        dict(
                            key="a",
                            guild_id="10",
                        )
                    ]
                ),
            )
            status = data["items"][0]
            assert status["state"] == "ready"
            assert status["history"]["gaps"] == [["2025-02-02", "2025-02-03"]]
            assert status["embeddings"]["indexed"] == 33
            assert status["embeddings"]["pending"] == 63
            assert status["activity"]["built_channel_days"] == 366

        async with engine.begin() as conn:
            await conn.execute(
                text("""
                INSERT INTO discord.message
                    (channel_id,message_id,author_id,first_seen_at,kind,
                        first_source,content)
                VALUES (11,intelligence.day_id('2026-01-01'),5,now(),0,1,'new')
            """)
            )

        async with container() as request:
            job = await request.get(BuildUc)
            assert (await job.act(command=BuildCm(guild_id=10))).processed == 1

        async with engine.connect() as conn:
            assert (
                await conn.scalar(
                    text("""
                SELECT count(*) FROM intelligence.topic WHERE kind='episode'
            """)
                )
                == 1
            )

        await _samples(
            container=container,
            engine=engine,
        )
        history = AsyncMock()
        monkeypatch.setattr(DiscordHistory, "page", history)
        topic = await _overview(container=container)
        await _review(
            container=container,
            monkeypatch=monkeypatch,
            engine=engine,
        )
        history.assert_not_awaited()

        await _changes(
            container=container,
            engine=engine,
        )

        await _midnight(
            container=container,
            engine=engine,
        )

        monkeypatch.setenv("ANALYTICS__BATCH", "1")
        await _single_day_batches(engine=engine)
        await _long_excerpt(
            container=container,
            engine=engine,
        )
        other = sources - public
        new_grants = HistoryGrants(
            bot=sources,
            reader=other,
        )
        monkeypatch.setattr(
            DiscordHistory, "current", AsyncMock(return_value=new_grants)
        )

        async with container() as request:
            handler = await request.get(Handlers)
            data = await handler.call(
                name="analytics_status",
                arguments=dict(
                    items=[
                        dict(
                            key="changed",
                            guild_id="10",
                        )
                    ]
                ),
            )
            assert data["items"][0]["build_id"] is None
            assert data["items"][0]["embeddings"]["indexed"] == 0
            denied = await handler.call(
                name="topic_details",
                arguments=_arguments(topic=topic),
            )
            assert denied["items"][0]["build_id"] is None
            assert "excerpts" not in denied["items"][0]
            args = _arguments(topic=topic)
            args["items"][0].pop("seed")
            closed = await handler.call(name="topic_evolution", arguments=args)
            assert "months" not in closed["items"][0]

    finally:
        await container.close()


async def _changes(
    *,
    container: AsyncContainer,
    engine: AsyncEngine,
) -> None:
    first = year()[0].id

    revision = 1

    for statement, total, indexed in (
        (
            "UPDATE discord.message SET content='edited' WHERE message_id=:id",
            96,
            32,
        ),
        (
            """UPDATE intelligence.embedding
            SET version=sha256(convert_to('edited','UTF8'))
            WHERE message_id=:id""",
            96,
            33,
        ),
        ("DELETE FROM discord.message WHERE message_id=:id", 95, 32),
        (
            """INSERT INTO discord.message
            (channel_id,message_id,author_id,first_seen_at,kind,
            first_source,content) VALUES (11,:id,1,now(),0,1,'late')""",
            96,
            32,
        ),
    ):
        async with engine.begin() as conn:
            await conn.execute(text(statement), dict(id=first))
            assert not await conn.scalar(
                text("""
                SELECT count(*) FROM intelligence.topic_month
                WHERE month='2025-01-01'
            """)
            )
            assert (
                await conn.scalar(
                    text("""
                SELECT count(*) FROM intelligence.activity
                WHERE day='2025-01-01'
            """)
                )
                == 0
            )

        async with container() as request:
            handler = await request.get(Handlers)
            data = await handler.call(
                name="server_overview",
                arguments=dict(
                    items=[
                        dict(
                            key="dirty",
                            guild_id="10",
                            period=dict(
                                start="2025-01-01T00:00:00Z",
                                end="2026-01-01T00:00:00Z",
                            ),
                        )
                    ]
                ),
            )
            assert data["items"][0]["state"] == "building"
            assert "totals" not in data["items"][0]

        async with container() as request:
            job = await request.get(BuildUc)
            assert (await job.act(command=BuildCm(guild_id=10))).processed == 1

        async with engine.connect() as conn:
            result = await conn.execute(
                text("""
                SELECT sum(messages),sum(indexed) FROM intelligence.activity
            """)
            )
            assert tuple(result.one()) == (total + 1, indexed)
            revision += 1
            revisions = await conn.scalars(
                text("""
                SELECT revision FROM intelligence.analytics_month
                WHERE month<'2026-01-01' ORDER BY month
            """)
            )
            assert list(revisions) == [revision] + [1] * 11


async def _overview(
    *,
    container: AsyncContainer,
) -> str:
    async with container() as request:
        handler = await request.get(Handlers)
        data = await handler.call(
            name="server_overview",
            arguments=dict(
                items=[
                    dict(
                        key="year",
                        compare_to="previous_period",
                        guild_id="10",
                        period=dict(
                            start="2025-01-01T00:00:00Z",
                            end="2026-01-01T00:00:00Z",
                        ),
                    ),
                    dict(
                        key="edge",
                        guild_id="10",
                        bucket="day",
                        period=dict(
                            start="2025-01-01T00:00:00.000001Z",
                            end="2025-01-01T00:03:00Z",
                        ),
                    ),
                    dict(
                        key="month",
                        guild_id="10",
                        period=dict(
                            start="2025-01-01T00:01:00Z",
                            end="2025-02-01T00:01:00Z",
                        ),
                    ),
                ]
            ),
        )
        annual, edge, month = data["items"]
        assert not data["messages"]
        assert annual["topics"] == "ready"
        assert annual["turns"] == 96
        assert annual["baseline"]["turns"] is None
        assert annual["top_topics"][0]["change_pp"] is None
        comparison = await handler.call(
            name="server_overview",
            arguments=dict(
                items=[
                    dict(
                        key="growth",
                        guild_id="10",
                        compare_to="previous_period",
                        period=dict(
                            start="2025-08-01T00:00:00Z",
                            end="2025-09-01T00:00:00Z",
                        ),
                    )
                ]
            ),
        )
        growth = comparison["items"][0]
        assert growth["baseline"]["turns"] == 5
        assert sorted(row["change_pp"] for row in growth["top_topics"]) == [
            -35.555556,
            44.444444,
        ]
        first, second = annual["top_topics"]
        assert first["turns_by_bucket"] == [4] * 12
        assert first["share"] == 0.5
        assert first["authors"] == 4
        assert second["turns_by_bucket"][4:7] == [0, 0, 0]
        assert annual["snapshot_revisions"] == [1] * 12
        assert annual["coverage_by_bucket"][1] == "gap"
        assert second["change_pp_by_bucket"][1:3] == [None, None]
        assert second["change_pp_by_bucket"][7] == 44.444444
        args = _arguments(topic=second["topic_id"])
        args["items"][0].pop("seed")
        evolution = await handler.call(name="topic_evolution", arguments=args)
        months = evolution["items"][0]["months"]
        assert len(months) == 12
        assert months[0]["noise_turns"] == 1
        assert months[1]["coverage"] == "gap"
        assert months[1]["share"] is None
        assert months[1]["observed_share"] == 0.444444
        assert months[4]["turns"] == 0 and months[4]["share"] == 0
        assert months[7]["parents"][0]["kind"] == "return"
        assert months[7]["distance"] is None
        assert edge["turns"] == 2
        assert edge["top_topics"][0]["discussions"] == 0
        assert month["turns"] == 9
        await _details(
            handler=handler,
            topic=first["topic_id"],
        )
        assert annual["totals"] == dict(
            messages=96,
            authors=4,
            active_days=12,
            texts=96,
            indexed=33,
            failed=0,
        )
        assert [x["messages"] for x in annual["timeline"]] == [
            9,
            9,
            9,
            9,
            5,
            5,
            5,
            9,
            9,
            9,
            9,
            9,
        ]
        assert annual["history"]["gaps"] == [["2025-02-02", "2025-02-03"]]
        assert edge["totals"]["messages"] == 2
        assert edge["totals"]["authors"] == 2
        assert edge["totals"]["indexed"] == 0
        assert month["totals"]["messages"] == 9
        assert [x["messages"] for x in month["timeline"]] == [8, 1]

        return str(first["topic_id"])


async def _midnight(
    *,
    container: AsyncContainer,
    engine: AsyncEngine,
) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text("""
            INSERT INTO discord.message
            (channel_id,message_id,author_id,first_seen_at,kind,first_source,
                content,reply_to_id)
            SELECT 11,intelligence.day_id('2026-01-01')+(ms::bigint<<22),
                author,now(),0,1,'part',
                CASE WHEN reply=1 THEN intelligence.day_id('2026-01-01') END
            FROM (VALUES (-30000,5,NULL),(25000,5,NULL),(26000,5,1),
                (27000,5,NULL),(28000,6,NULL)) v(ms,author,reply)
        """)
        )

    for expected in ([3, 2, 1], [1, 2, 2, 1]):
        async with container() as request:
            job = await request.get(BuildUc)
            await job.act(command=BuildCm(guild_id=10))

        async with engine.begin() as conn:
            sizes = await conn.scalars(
                text("""
                SELECT count(*) FROM intelligence.turn_line
                WHERE day>='2025-12-31'
                GROUP BY turn_id ORDER BY turn_id
            """)
            )
            assert list(sizes) == expected
            groups = await conn.scalars(
                text("""
                SELECT count(*) FROM intelligence.turn_line
                WHERE day>='2025-12-31'
                GROUP BY discussion ORDER BY discussion
            """)
            )
            assert list(groups) == ([6] if len(expected) == 3 else [1, 5])
            assert (
                await conn.scalar(
                    text("""
                SELECT count(*) FROM intelligence.turn_line
                WHERE reason='reply'
            """)
                )
                == 1
            )

            if len(expected) == 3:
                await conn.execute(
                    text("""
                    INSERT INTO discord.sync_gap
                        (guild_id,channel_id,from_at,until_at,reason,scope)
                    VALUES (10,11,'2025-12-31 23:59:40 UTC',
                        '2025-12-31 23:59:50 UTC',1,1)
                """)
                )


async def _samples(
    *,
    container: AsyncContainer,
    engine: AsyncEngine,
) -> None:
    async with engine.connect() as conn:
        result = await conn.execute(
            text("""
            SELECT build,topic,share FROM intelligence.daily_share
            WHERE day='2025-01-01' AND topic IS NOT NULL ORDER BY topic
        """)
        )
        build, topic, share = result.first() or (0, 0, 0)
        assert share == 4 / 9

    async with container() as request:
        store = await request.get(IExcerpts)
        window = Overview(
            period=Period(
                start=datetime(2025, 1, 1, tzinfo=UTC),
                end=datetime(2026, 1, 1, tzinfo=UTC),
            ),
            bucket="month",
        )
        quotes = await store.sample(
            build=build,
            topic=topic,
            window=window,
            seed=10,
        )
        assert len(quotes) == 12
        assert len({q.discussion for q in quotes}) == 3
        assert all(q.channel == 11 and q.content for q in quotes)
        assert quotes == await store.sample(
            build=build,
            topic=topic,
            window=window,
            seed=10,
        )
        assert quotes != await store.sample(
            build=build,
            topic=topic,
            window=window,
            seed=11,
        )


async def _long_excerpt(
    *,
    container: AsyncContainer,
    engine: AsyncEngine,
) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text("""
            INSERT INTO discord.message
            (channel_id,message_id,author_id,first_seen_at,kind,first_source,
                content)
            SELECT 11,intelligence.day_id('2026-01-01')+(i::bigint<<22),
                i/2,now(),0,1,'extended discussion '||i
            FROM generate_series(4000000,4000039) i
        """)
        )

    async with container() as request:
        job = await request.get(BuildUc)
        await job.act(command=BuildCm(guild_id=10))

    async with engine.connect() as conn:
        build, topic = (
            await conn.execute(
                text("""
            SELECT build,topic FROM intelligence.discussion WHERE turns=20
        """)
            )
        ).one()

    window = Overview(
        period=Period(
            start=datetime(2026, 1, 1, tzinfo=UTC),
            end=datetime(2026, 1, 2, tzinfo=UTC),
        ),
        bucket="day",
    )

    async with container() as request:
        store = await request.get(IExcerpts)
        quotes = await store.sample(
            build=build,
            topic=topic,
            window=window,
            seed=10,
        )
        assert len(quotes) == 10
        assert sum(q.focal for q in quotes) == 2
        numbers = [int((q.content or "").split()[-1]) for q in quotes]
        assert numbers == list(range(numbers[0], numbers[0] + 10))
        assert numbers[0] % 2 == 0

    async with container() as request:
        handler = replace(await request.get(Handlers), budget=2400)
        item: dict[str, Any] = dict(
            key="long",
            guild_id="10",
            topic_id=str(topic),
            period=dict(
                start=window.period.start.isoformat(),
                end=window.period.end.isoformat(),
            ),
        )
        seen: set[str] = set()

        for _ in range(20):
            page = await handler.call(
                name="list_topics_for_review",
                arguments=dict(items=[item]),
            )
            card = page["items"][0]["cards"][0]
            (group,) = card["excerpts"]

            for turn in group["turns"]:
                assert len(turn["messages"]) == 2
                assert turn["turn_id"] not in seen
                seen.add(turn["turn_id"])

            if not card["has_more"]:
                assert card["sample_cursor"] is None
                break

            item["sample_cursor"] = card["sample_cursor"]

        else:
            pytest.fail("sample cursor never exhausted")

        assert len(seen) == 20

    async with engine.begin() as conn:
        await conn.execute(
            text("""
            DELETE FROM discord.message WHERE channel_id=11 AND message_id=:id
        """),
            dict(id=quotes[0].message),
        )

    async with container() as request:
        store = await request.get(IExcerpts)
        assert not await store.sample(
            build=build,
            topic=topic,
            window=window,
            seed=10,
        )


def _arguments(
    *,
    topic: str,
) -> dict[str, Any]:
    return dict(
        items=[
            dict(
                key="topic",
                guild_id="10",
                topic_id=topic,
                seed=41,
                period=dict(
                    start="2025-01-01T00:00:00Z",
                    end="2026-01-01T00:00:00Z",
                ),
            )
        ]
    )


async def _details(
    *,
    handler: Handlers,
    topic: str,
) -> None:
    data = await handler.call(
        name="topic_details",
        arguments=_arguments(topic=topic),
    )
    item = data["items"][0]
    assert item["topic"]["topic_id"] == topic
    assert item["channels"] == ["11"]
    assert item["seed"] == 41
    assert len(item["excerpts"]) == 3

    for group in item["excerpts"]:
        assert len(group["turns"]) == 4
        assert group["turns"][0]["author_name"] == "pilot"

        for turn in group["turns"]:
            message = turn["messages"][0]
            assert message["content"].startswith("обсуждаем новую модель")
            assert message["jump_url"].endswith(message["message_id"])

    small = replace(handler, budget=5000)
    limited = await small.call(
        name="topic_details",
        arguments=_arguments(topic=topic),
    )
    fewer = limited["items"][0]
    assert fewer["limited"]
    assert 0 < len(fewer["excerpts"]) < 3
    assert all(t["messages"] for t in fewer["excerpts"][0]["turns"])


async def _single_day_batches(
    *,
    engine: AsyncEngine,
) -> None:
    async with engine.begin() as conn:
        before = (
            await conn.execute(
                text("""
            SELECT message_id,turn_id,discussion,parent,reason
            FROM intelligence.turn_line WHERE day>='2025-12-31'
            ORDER BY message_id
        """)
            )
        ).all()
        await conn.execute(
            text("""
            UPDATE discord.message SET content=content
            WHERE message_id>=intelligence.day_id('2025-12-31')
        """)
        )

    container = create_container()

    try:
        for expected in [1, 1, 0]:
            async with container() as request:
                job = await request.get(BuildUc)
                result = await job.act(command=BuildCm(guild_id=10))
                assert result.processed == expected

        async with engine.connect() as conn:
            after = await conn.execute(
                text("""
                SELECT message_id,turn_id,discussion,parent,reason
                FROM intelligence.turn_line WHERE day>='2025-12-31'
                ORDER BY message_id
            """)
            )
            assert after.all() == before

    finally:
        await container.close()


async def _review(
    *,
    container: AsyncContainer,
    monkeypatch: pytest.MonkeyPatch,
    engine: AsyncEngine,
) -> None:
    listing = "list_topics_for_review"
    write = "label_topics"
    period = _arguments(topic="1")["items"][0]["period"]
    base = dict(
        key="queue",
        guild_id="10",
        period=period,
        limit=1,
    )
    args = dict(items=[base])

    async with container() as request:
        handler = await request.get(Handlers)
        page = (
            await handler.call(
                name=listing,
                arguments=args,
            )
        )["items"][0]
        assert page["remaining"] == 2
        first = page["cards"][0]
        assert len(first["excerpts"]) == 3
        assert "title" not in first
        follow = dict(
            items=[
                dict(
                    base,
                    topic_id=first["topic_id"],
                    sample_cursor=first["sample_cursor"],
                )
            ]
        )
        more = await handler.call(
            name=listing,
            arguments=follow,
        )
        assert more == await handler.call(
            name=listing,
            arguments=follow,
        )
        groups = first["excerpts"] + more["items"][0]["cards"][0]["excerpts"]
        assert len({g["discussion_id"] for g in groups}) == 6
        small = replace(handler, budget=1800)
        limited = (
            await small.call(
                name=listing,
                arguments=args,
            )
        )["items"][0]
        assert limited["limited"]
        assert limited["cards"][0]["has_more"]
        assert limited["cards"][0]["excerpts"][0]["turns"][0]["messages"]
        other = await handler.call(
            name=listing,
            arguments=dict(
                items=[dict(base, cursor=page["next_cursor"])],
            ),
        )
        second = other["items"][0]["cards"][0]
        assert first["topic_id"] != second["topic_id"]
        assert other["items"][0]["next_cursor"] is None
        label = dict(
            key="save",
            guild_id="10",
            topic_id=first["topic_id"],
            expected_revision=first["revision"],
            action="label",
            title="Tournament",
        )
        denied = await handler.call(
            name=write,
            arguments=dict(items=[label]),
        )
        assert denied["items"][0]["error"] == "unavailable_or_stale"

    monkeypatch.setenv("MCP__EDIT_TOPICS", "true")
    editor = create_container()

    try:
        tool = next(
            t
            for t in definitions(
                batch=10,
                editor=True,
            )
            if t.name == write
        )
        assert tool.annotations and tool.annotations.readOnlyHint is False

        async with editor() as request:
            handler = await request.get(Handlers)
            defer = dict(
                key="later",
                guild_id="10",
                topic_id=second["topic_id"],
                expected_revision=second["revision"],
                action="defer",
            )
            response = await handler.call(
                name=write,
                arguments=dict(
                    items=[
                        label,
                        dict(label, key="conflict", title="Other"),
                        dict(label, key="foreign", guild_id="20"),
                        defer,
                    ]
                ),
            )
            saved, conflict, foreign, later = response["items"]
            assert saved["revision"] == first["revision"] + 1
            assert conflict["error"] == "stale_revision"
            assert foreign["error"] == "unavailable_or_stale"
            assert later["status"] == "deferred"
            replay = await handler.call(
                name=write,
                arguments=dict(items=[label]),
            )
            assert replay["items"] == [saved]
            stale = await handler.call(
                name=listing,
                arguments=follow,
            )
            assert stale["items"][0]["error"] == "stale_cursor"
            mixed = dict(
                defer,
                expected_revision=later["revision"],
                action="mixed",
            )
            sources = frozenset(
                {
                    Source(
                        guild_id=10,
                        channel_id=11,
                    )
                }
            )
            allowed = HistoryGrants(
                bot=sources,
                reader=sources,
            )
            revoked = HistoryGrants(
                bot=sources,
                reader=frozenset(),
            )

            with monkeypatch.context() as patch:
                patch.setattr(
                    DiscordHistory,
                    "current",
                    AsyncMock(side_effect=[allowed, revoked]),
                )
                failed = await handler.call(
                    name=write,
                    arguments=dict(items=[mixed]),
                )
                assert failed["items"][0]["error"] == "unavailable_or_stale"

            pending = await handler.call(
                name=listing,
                arguments=dict(items=[dict(base, status="deferred")]),
            )
            assert pending["items"][0]["remaining"] == 1
            changed = await handler.call(
                name=write,
                arguments=dict(items=[mixed]),
            )
            assert changed["items"][0]["status"] == "mixed"

            rename = dict(
                label,
                expected_revision=saved["revision"],
                title="Cup",
            )
            renamed = await handler.call(
                name=write,
                arguments=dict(items=[rename]),
            )
            assert renamed["items"][0]["revision"] == saved["revision"] + 1

    finally:
        await editor.close()

    async with container() as request:
        handler = await request.get(Handlers)
        empty = await handler.call(
            name=listing,
            arguments=args,
        )
        assert empty["items"][0]["remaining"] == 0
        flagged = await handler.call(
            name=listing,
            arguments=dict(items=[dict(base, status="mixed")]),
        )
        assert flagged["items"][0]["cards"][0]["topic_id"] == second["topic_id"]
        data = await handler.call(
            name="server_overview",
            arguments=dict(items=[dict(base, limit=2)]),
        )
        assert {t["title"] for t in data["items"][0]["top_topics"]} == {
            None,
            "Cup",
        }

    async with engine.connect() as conn:
        assert (
            await conn.scalar(
                text(
                    "SELECT count(*) FROM intelligence.topic_decision "
                    "WHERE editor=101"
                )
            )
            == 4
        )


def test_monthly_lineage(monkeypatch: pytest.MonkeyPatch) -> None:
    asyncio.run(isolated(monkeypatch=monkeypatch, scenario=_lineage))


async def _lineage(*, monkeypatch: pytest.MonkeyPatch, database: str) -> None:
    monkeypatch.setenv("DISCORD__SOURCES", '{"10":[11]}')
    monkeypatch.setenv("MCP__SOURCES", '{"10":[11]}')
    monkeypatch.setenv("DISCORD__READER_ID", "101")
    monkeypatch.setenv("MCP__EDIT_TOPICS", "true")
    monkeypatch.setenv("DISCORD__RETENTION_DAYS", "36500")
    monkeypatch.setenv("ANALYTICS__DAYS", "366")
    monkeypatch.setenv("ANALYTICS__BATCH", "512")
    monkeypatch.setenv("ANALYTICS__ENABLED", "true")
    clock = Mock()
    clock.now.return_value = datetime(2026, 1, 1, tzinfo=UTC)
    monkeypatch.setattr(reporting, "datetime", clock)
    monkeypatch.setattr(worker, "datetime", clock)
    sources = frozenset({Source(guild_id=10, channel_id=11)})
    grants = HistoryGrants(bot=sources, reader=sources)
    monkeypatch.setattr(
        DiscordHistory, "current", AsyncMock(return_value=grants)
    )
    container = create_container()

    try:
        engine = await container.get(AsyncEngine)
        assert engine.url.database == database

        async with engine.begin() as conn:
            for stmt in """
                INSERT INTO discord.guild VALUES (10,'test',1);
                INSERT INTO discord.channel(channel_id,guild_id,kind)
                    VALUES(11,10,0);
                INSERT INTO discord.channel_sync(channel_id,since_id,state,
                    verified_at)
                    VALUES(11,1,2,now())
            """.split(";"):
                await conn.execute(text(stmt))

        await _verify_transitions(container=container, engine=engine)
        await _verify_topic_boundaries(container=container, engine=engine)
        await _verify_directions(
            container=container,
            engine=engine,
        )

    finally:
        await container.close()


async def _verify_transitions(
    *, container: AsyncContainer, engine: AsyncEngine
) -> None:
    profile = await container.get(Profile)
    base = _arguments(topic="1")["items"][0]
    base.pop("seed")
    base.pop("topic_id")

    for phase in range(3):
        async with engine.begin() as conn:
            await conn.execute(
                text("""
                INSERT INTO discord.message
                    (channel_id,message_id,author_id,first_seen_at,kind,
                        first_source,content)
                SELECT 11,intelligence.day_id(make_date(2025,m,d)),1,now(),0,1,
                    CASE WHEN d>2 THEN 'beta branch' ELSE 'alpha atlas' END
                FROM generate_series(1,5) m,
                    generate_series(1,CASE WHEN m=2 THEN 4 ELSE 2 END) d
                WHERE CASE WHEN m=1 THEN 0 WHEN m=5 THEN 2 ELSE 1 END=:phase
            """),
                dict(phase=phase),
            )
            await conn.execute(
                text("""
                INSERT INTO intelligence.embedding
                    (channel_id,message_id,version,profile,embedding)
                SELECT channel_id,message_id,sha256(convert_to(content,'UTF8')),
                    :profile, array_fill(CASE WHEN
                        message_id>=intelligence.day_id('2025-04-01')
                        THEN -1::real ELSE 1::real END,ARRAY[768])::vector
                FROM discord.message ON CONFLICT DO NOTHING
            """),
                dict(profile=profile.text_key),
            )

        async with container() as request:
            job = await request.get(BuildUc)
            await job.act(command=BuildCm(guild_id=10))
            handler = await request.get(Handlers)
            overview = await handler.call(
                name="server_overview", arguments=dict(items=[base])
            )
            topic = overview["items"][0]["top_topics"][0]

            if phase == 1:
                assert (
                    topic["status"] == "needs_review" and topic["title"] is None
                )
                queue = await handler.call(
                    name="list_topics_for_review", arguments=dict(items=[base])
                )
                cards = queue["items"][0]["cards"]
                assert len(cards) == 2 and all(c["reason"] for c in cards)
                report = await handler.call(
                    name="topic_evolution",
                    arguments=dict(
                        items=[dict(base, topic_id=topic["topic_id"])]
                    ),
                )
                months = report["items"][0]["months"]
                assert len(months[0]["children"]) == 2
                assert months[1]["parents"][0]["kind"] == "split"
                assert len(months[2]["parents"]) == 2
                assert months[2]["parents"][0]["kind"] == "merge"
                assert months[3]["parents"][0]["kind"] == "shift"
                assert months[3]["distance"] == 2
                assert months[3]["change_pp"] == 0

            if phase == 2:
                assert topic["title"] == "Atlas"
                assert topic["distance_by_bucket"][4] == 0
                continue

            saved = await handler.call(
                name="label_topics",
                arguments=dict(
                    items=[
                        dict(
                            key="sign",
                            guild_id="10",
                            topic_id=topic["topic_id"],
                            expected_revision=topic["revision"],
                            action="label",
                            title="Atlas",
                        )
                    ]
                ),
            )
            assert saved["items"][0]["status"] == "labelled"


async def _verify_topic_boundaries(
    *,
    container: AsyncContainer,
    engine: AsyncEngine,
) -> None:
    # adjacent pairs have cosine 0.895 but the endpoints only 0.64.
    profile = await container.get(Profile)

    async with engine.begin() as conn:
        await conn.execute(
            text("""
            INSERT INTO discord.message
                (channel_id,message_id,author_id,first_seen_at,kind,
                    first_source,content)
            SELECT 11,intelligence.day_id(make_date(2025,6,d)),1,now(),0,1,
                CASE WHEN d<=20 THEN 'background context'
                    ELSE 'weekly project '||CASE d WHEN 21 THEN 'lunar'
                        WHEN 22 THEN 'orbit' ELSE 'solar' END END
            FROM generate_series(1,23) d
        """),
        )

        await conn.execute(
            text("""
            INSERT INTO intelligence.embedding
                (channel_id,message_id,version,profile,embedding)
            SELECT channel_id,message_id,sha256(convert_to(content,'UTF8')),
                :profile,(CASE split_part(content,' ',3)
                    WHEN 'lunar' THEN ARRAY[0.8,0.6,0,0]
                    WHEN 'orbit' THEN ARRAY[0.8,0.424264,0.424264,0]
                    WHEN 'solar' THEN ARRAY[0.8,0,0.6,0]
                    ELSE ARRAY[0,0,0,1] END || array_fill(0,ARRAY[764]))::vector
            FROM discord.message
            WHERE message_id>=intelligence.day_id('2025-06-01')
        """),
            dict(profile=profile.text_key),
        )

    async with container() as request:
        job = await request.get(BuildUc)
        await job.act(command=BuildCm(guild_id=10))

    async with engine.connect() as conn:
        first, bridge, last = await conn.scalars(
            text("""
            SELECT topic FROM intelligence.discussion
            WHERE id>=intelligence.day_id('2025-06-21') ORDER BY id
        """),
        )

        assert first is not None and first == bridge
        assert last is not None and last != first


async def _verify_directions(
    *,
    container: AsyncContainer,
    engine: AsyncEngine,
) -> None:
    profile = await container.get(Profile)
    base = _arguments(topic="1")["items"][0]
    base.pop("seed")
    base.pop("topic_id")
    base.update(
        period=dict(
            start="2025-07-01T00:00:00Z",
            end="2025-09-01T00:00:00Z",
        ),
        limit=1,
    )

    async with engine.begin() as conn:
        await conn.execute(
            text("""
            INSERT INTO discord.message
                (channel_id,message_id,author_id,first_seen_at,kind,
                    first_source,content)
            SELECT 11,intelligence.day_id(make_date(2025,m,d)),1,now(),0,1,
                CASE d WHEN 1 THEN 'alpha moon lander'
                    WHEN 2 THEN 'bridge orbit mission'
                    ELSE 'gamma star flight' END
            FROM generate_series(7,8) m,generate_series(1,3) d
        """)
        )

        await conn.execute(
            text("""
            INSERT INTO intelligence.embedding
                (channel_id,message_id,version,profile,embedding)
            SELECT channel_id,message_id,sha256(convert_to(content,'UTF8')),
                :profile,(CASE split_part(content,' ',1)
                    WHEN 'alpha' THEN ARRAY[0,0,0,0,1,0]
                    WHEN 'bridge' THEN ARRAY[0,0,0,0,0.65,0.7599]
                    ELSE ARRAY[0,0,0,0,-0.2,0.9798] END ||
                    array_fill(0,ARRAY[762]))::vector
            FROM discord.message
            WHERE message_id>=intelligence.day_id('2025-07-01')
        """),
            dict(profile=profile.text_key),
        )

    async with container() as request:
        job = await request.get(BuildUc)
        await job.act(command=BuildCm(guild_id=10))
        handler = await request.get(Handlers)
        response = await handler.call(
            name="server_overview",
            arguments=dict(items=[base]),
        )
        overview = response["items"][0]
        assert len(overview["top_topics"]) == 1
        (direction,) = overview["top_directions"]
        assert direction["turns_by_bucket"] == [2, 2]
        assert direction["share"] == 0.666667
        assert len(direction["topics"]) == 2

        await _direction_tools(
            handler=handler,
            direction=direction,
            base=base,
        )

        for member in direction["topics"]:
            details = await handler.call(
                name="topic_details",
                arguments=_arguments(topic=member["topic_id"]),
            )
            assert (
                details["items"][0]["topic"]["direction_id"]
                == direction["direction_id"]
            )

    async with engine.begin() as conn:
        await conn.execute(
            text("""
            UPDATE intelligence.analytics_build SET direction_version=NULL
        """)
        )

    async with container() as request:
        job = await request.get(BuildUc)
        await job.act(command=BuildCm(guild_id=10))
        handler = await request.get(Handlers)
        refreshed = await handler.call(
            name="server_overview",
            arguments=dict(items=[base]),
        )
        (saved,) = refreshed["items"][0]["top_directions"]
        assert saved["title"] == "Space"
        assert saved["direction_id"] == direction["direction_id"]
        assert saved["revision"] > direction["revision"]

    await _direction_regrouping(
        container=container,
        members=[int(m["topic_id"]) for m in saved["topics"]],
        original=int(saved["direction_id"]),
    )

    async with engine.begin() as conn:
        await conn.execute(
            text("""
            DELETE FROM discord.message
            WHERE message_id=intelligence.day_id('2025-08-02')
        """)
        )

    async with container() as request:
        handler = await request.get(Handlers)
        response = await handler.call(
            name="server_overview",
            arguments=dict(items=[base]),
        )
        assert "top_directions" not in response["items"][0]
        job = await request.get(BuildUc)
        await job.act(command=BuildCm(guild_id=10))
        response = await handler.call(
            name="server_overview",
            arguments=dict(items=[base]),
        )
        assert response["items"][0]["top_directions"] == []


async def _direction_tools(
    *,
    handler: Handlers,
    direction: dict[str, Any],
    base: dict[str, Any],
) -> None:
    target = dict(base, direction_id=direction["direction_id"])
    target.pop("limit")
    listing = "list_directions_for_review"
    response = await handler.call(name=listing, arguments=dict(items=[base]))
    (card,) = response["items"][0]["cards"]
    assert card["direction_id"] == target["direction_id"]
    assert "title" not in card
    members = {m["topic_id"] for m in direction["topics"]}
    assert {e["topic_id"] for e in card["excerpts"][:2]} == members
    continuation = await handler.call(
        name=listing,
        arguments=dict(
            items=[dict(target, sample_cursor=card["sample_cursor"])]
        ),
    )
    (more,) = continuation["items"][0]["cards"]
    assert not more["has_more"]
    assert (
        len({e["discussion_id"] for e in card["excerpts"] + more["excerpts"]})
        == 4
    )
    label = dict(
        key="save",
        guild_id="10",
        direction_id=card["direction_id"],
        expected_revision=card["revision"],
        title="Space",
        action="label",
    )
    saved = await handler.call(
        name="label_directions",
        arguments=dict(
            items=[
                label,
                dict(label, key="retry"),
                dict(label, key="stale", title="Other"),
            ]
        ),
    )
    first, replay, conflict = saved["items"]
    assert first["revision"] == replay["revision"] == card["revision"] + 1
    assert conflict["error"] == "stale_revision"
    response = await handler.call(
        name="direction_details",
        arguments=dict(items=[dict(target, seed=41)]),
    )
    details = response["items"][0]
    assert details["direction"]["title"] == "Space"
    assert details["direction"]["turns"] == 4
    assert len(details["excerpts"]) == 3
    response = await handler.call(
        name="direction_evolution",
        arguments=dict(items=[target]),
    )
    july, august = response["items"][0]["months"]
    assert july["events"] == ["first_observed"]
    assert set(july["topic_ids"]) == members
    assert august["parents"][0]["direction_id"] == card["direction_id"]
    assert august["change_pp"] == 0
    assert august["turns"] == 2


async def _direction_regrouping(
    *,
    container: AsyncContainer,
    members: list[int],
    original: int,
) -> None:
    async with container() as request:
        months = await request.get(IMonths)
        session = await request.get(AsyncSession)
        rows = (
            await session.execute(
                text("""
            SELECT build,topic FROM intelligence.topic_month
            WHERE month='2025-02-01' ORDER BY topic
        """)
            )
        ).all()
        left, right = rows
        build = left.build
        first, second = members

        # force a tie between two heirs of a labelled direction
        await months.replace_directions(
            build=build,
            version="test",
            membership={
                first: first,
                left.topic: first,
                second: second,
                right.topic: second,
            },
        )
        groups = (
            await session.execute(
                text("""
            SELECT DISTINCT r.topic,r.title,r.status FROM
                intelligence.direction_review r
            JOIN intelligence.direction_member g ON g.build=r.build AND
                g.direction=r.topic
        """)
            )
        ).all()
        assert len(groups) == 2

        for group in groups:
            assert group.topic != original
            assert group.title is None and group.status == "needs_review"

        kinds = list(
            await session.scalars(
                text("""
            SELECT kind FROM intelligence.direction_link
            WHERE month IN ('2025-02-01','2025-03-01') ORDER BY month
        """)
            )
        )
        assert kinds == ["split", "split", "merge", "merge"]

        await months.replace_directions(
            build=build,
            version="test",
            membership={
                first: first,
                left.topic: first,
                second: first,
                right.topic: first,
            },
        )
        links = list(
            await session.scalars(
                text("""
            SELECT kind FROM intelligence.direction_link
            WHERE month IN ('2025-02-01','2025-03-01') ORDER BY month
        """)
            )
        )
        assert links == ["continuation", "continuation"]
        await session.rollback()


def _user_query(
    *,
    user: str = "1",
) -> dict[str, Any]:
    return dict(
        items=[
            dict(
                key="u",
                user_id=user,
                guild_id="10",
                period=dict(
                    start="2025-01-01T00:00:00Z",
                    end="2026-01-01T00:00:00Z",
                ),
            )
        ]
    )


async def _disabled_personal(
    *,
    container: AsyncContainer,
) -> None:
    for tool in ("similar_users", "trend_origins"):
        assert tool not in {t.name for t in definitions(batch=10)}
        assert tool in {t.name for t in definitions(batch=10, personal=True)}

    async with container() as request:
        handler = await request.get(Handlers)
        query = _user_query()
        del query["items"][0]["user_id"]
        denied = await handler.call(name="trend_origins", arguments=query)
        assert denied["items"][0]["error"] == "unavailable_or_stale"

        response = await handler.call(
            name="user_constellation",
            arguments=_user_query(),
        )

        assert response["items"][0]["error"] == "unavailable_or_stale"


def test_personal_snapshots(monkeypatch: pytest.MonkeyPatch) -> None:
    asyncio.run(
        isolated(
            monkeypatch=monkeypatch,
            scenario=_personal_snapshots,
        )
    )


async def _personal_snapshots(
    *,
    monkeypatch: pytest.MonkeyPatch,
    database: str,
) -> None:
    monkeypatch.setenv("DISCORD__SOURCES", '{"10":[11,12]}')
    monkeypatch.setenv("MCP__SOURCES", '{"10":[11,12]}')
    monkeypatch.setenv("DISCORD__READER_ID", "101")
    monkeypatch.setenv("DISCORD__RETENTION_DAYS", "36500")
    monkeypatch.setenv("ANALYTICS__DAYS", "366")
    monkeypatch.setenv("ANALYTICS__BATCH", "500")
    monkeypatch.setenv("ANALYTICS__ENABLED", "true")
    monkeypatch.setenv("ANALYTICS__SYNTHETIC_GUILDS", "[10]")
    clock = Mock()
    clock.now.return_value = datetime(2026, 1, 1, tzinfo=UTC)
    monkeypatch.setattr(reporting, "datetime", clock)
    monkeypatch.setattr(worker, "datetime", clock)
    sources = frozenset(
        {
            Source(
                guild_id=10,
                channel_id=11,
            )
        }
    )
    grants = HistoryGrants(
        bot=sources,
        reader=sources,
    )
    monkeypatch.setattr(
        DiscordHistory, "current", AsyncMock(return_value=grants)
    )
    container = create_container()

    try:
        engine = await container.get(AsyncEngine)
        assert engine.url.database == database
        await seed_year(engine=engine)
        profile = await container.get(Profile)

        async with engine.begin() as conn:
            await conn.execute(
                text("""
                INSERT INTO intelligence.embedding
                    (channel_id,message_id,version,profile,embedding)
                SELECT channel_id,message_id,sha256(convert_to(content,'UTF8')),
                    CASE WHEN author_id=3 THEN 'other' ELSE :profile END,
                    (CASE WHEN author_id IN (2,3) THEN
                        ARRAY[0,0,1]
                        WHEN length(content)=2 OR
                            message_id=intelligence.day_id('2025-04-01')
                        THEN ARRAY[0,1,0] ELSE ARRAY[1,0,0] END
                        || array_fill(0,ARRAY[765]))::real[]::vector
                FROM discord.message
                WHERE author_id IN (1,3) OR message_id=(SELECT min(message_id)
                    FROM discord.message WHERE author_id=2)
            """),
                dict(profile=profile.text_key),
            )

        async with container() as request:
            job = await request.get(BuildUc)
            await job.act(command=BuildCm(guild_id=10))

        async with container() as request:
            handler = await request.get(Handlers)
            await _check_profile(handler=handler)

        async with engine.begin() as conn:
            await conn.execute(
                text("""
                DELETE FROM discord.message WHERE
                    message_id=intelligence.day_id('2025-04-01')
            """)
            )
            assert (
                await conn.scalar(
                    text("SELECT count(*) FROM intelligence.personal_month")
                )
                == 3
            )

        async with container() as request:
            handler = await request.get(Handlers)
            stale = await handler.call(
                name="user_evolution",
                arguments=_user_query(),
            )
            assert stale["items"][0]["state"] == "building"

        async with container() as request:
            job = await request.get(BuildUc)
            await job.act(command=BuildCm(guild_id=10))

        async with container() as request:
            handler = await request.get(Handlers)
            fresh = await handler.call(
                name="user_constellation",
                arguments=_user_query(),
            )
            assert fresh["items"][0]["turns"] == 32
            assert fresh["items"][0]["groups"][1]["turns"] == 12

        await _comparisons(container=container, engine=engine)

    finally:
        await container.close()


async def _check_profile(
    *,
    handler: Handlers,
) -> None:
    response = await handler.call(
        name="user_constellation",
        arguments=_user_query(),
    )
    data = response["items"][0]
    assert data["name"] == "pilot"
    assert data["turns"] == 33
    assert [g["turns"] for g in data["groups"]] == [20, 13]
    assert data["groups"][0]["largest_overlap"]["turns"] == 12
    assert data["server_topics"][0]["lift"] > 0
    centers = data["centroids"]
    assert centers["authors"] == 2
    assert abs(centers["balanced"] - 2**-0.5) < 1e-6
    assert abs(centers["by_message"] - (569 / 570) ** 0.5) < 1e-6

    history = await handler.call(
        name="user_evolution",
        arguments=_user_query(),
    )
    months = history["items"][0]["timeline"]
    assert len(months) == 12
    assert months[1]["state"] == "gap"
    assert months[2]["distance"] is None
    assert months[3]["distance"] == 0.2
    assert months[3]["change_pp"] == [-33.333333, 33.333333]
    assert months[4]["state"] == "insufficient"
    assert months[4]["change_pp"] is None
    assert months[8]["distance"] == 0
    assert months[8]["change_pp"] == [0, 0]

    limited = _user_query()
    limited["items"][0]["limit"] = 1
    sample = await handler.call(
        name="user_constellation",
        arguments=limited,
    )
    assert sample["items"][0]["other_turns"] == 13

    limited["items"][0]["period"]["start"] = "2025-01-02T00:00:00Z"
    invalid = await handler.call(
        name="user_evolution",
        arguments=limited,
    )
    assert invalid["items"][0]["error"] == "invalid_item"

    empty = await handler.call(
        name="user_constellation",
        arguments=_user_query(user="3"),
    )
    assert empty["items"][0]["centroids"]["reason"] == "no_vectors"
    assert empty["items"][0]["name"] is None


async def _comparisons(
    *, container: AsyncContainer, engine: AsyncEngine
) -> None:
    async with container() as request:
        handler = await request.get(Handlers)
        observed = await handler.call(
            name="similar_users",
            arguments=_user_query(user="2"),
        )
        assert any(
            row["name"] == "pilot" for row in observed["items"][0]["matches"]
        )

    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM intelligence.participation"))
        await conn.execute(
            text("""
            INSERT INTO intelligence.topic_review(build,topic)
            SELECT id,n FROM intelligence.analytics_build
            CROSS JOIN generate_series(1,3) n ON CONFLICT DO NOTHING
        """)
        )
        await conn.execute(
            text("""
            WITH topics AS (
                SELECT build,topic,row_number() OVER (ORDER BY topic) n
                FROM intelligence.topic_review
            ), events(m,a,d,n,v) AS (
                VALUES (3,1,1,1,4),(3,2,1,1,5),(3,1,2,2,4),(3,2,3,3,4),
                    (3,3,4,0,90),(4,4,1,1,7),(4,5,2,1,8),(4,6,7,1,3),
                    (4,4,3,2,8),(4,5,4,2,9),(4,4,5,3,10),
                    (4,5,5,3,15),(4,6,6,0,4)
            ), observations AS (
                SELECT *,make_date(2025,m,1) dt FROM events
            )
            INSERT INTO intelligence.participation
            SELECT (SELECT min(build) FROM topics),dt,a,
                intelligence.day_id(dt+d),coalesce(topic,0),
                intelligence.day_id(dt+d)+a,v,v,v,
                (ARRAY[CASE WHEN n=3 THEN 0 ELSE v END,
                    CASE WHEN n=3 THEN v ELSE 0 END]
                    || array_fill(0,ARRAY[766]))::real[]::vector,
                10*v,0,0,0
            FROM observations LEFT JOIN topics USING(n)
        """)
        )

    async with container() as request:
        handler = await request.get(Handlers)
        query = _user_query(user="2")
        query["items"][0]["period"]["end"] = "2025-04-01T00:00:00Z"
        response = await handler.call(name="similar_users", arguments=query)
        row = response["items"][0]["matches"][0]
        assert row["name"] == "pilot"
        assert row["topics"] == 0.5
        assert row["style"] == 1
        assert row["vector"] > 0.7
        assert row["without_largest"]["vector"] == 0
        assert row["without_largest"]["topics"] == 0
        assert len(row["common_topics"]) == 1
        query["items"][0]["period"]["end"] = "2026-01-01T00:00:00Z"

        for metric in ("vector", "style"):
            query["items"][0]["rank_by"] = metric
            response = await handler.call(name="similar_users", arguments=query)
            matches = response["items"][0]["matches"]
            assert matches[0]["reference_pairs"] > 0
            assert all(row["user_id"] != "2" for row in matches)

        del query["items"][0]["rank_by"]

        del query["items"][0]["user_id"]
        response = await handler.call(name="trend_origins", arguments=query)
        data = response["items"][0]
        assert data["excluded_months"] == ["2025-02-01"]
        assert [row["user_id"] for row in data["events"]] == ["1", "1", "2"]
        first, _, second = data["events"]
        assert first["first_observed"] and not second["first_observed"]
        assert first["early_topics"] == 2
        assert second["early_topics"] == 1
        assert first["newcomers"] == first["discussions"] == 3
        assert first["delay_seconds"] > 0
        assert first["server_rate"] == 3 / 11
        query["items"][0]["period"]["end"] = "2025-05-01T00:00:00Z"
        query["items"][0]["topic_id"] = first["topic_id"]
        filtered = await handler.call(name="trend_origins", arguments=query)
        assert len(filtered["items"][0]["events"]) == 2
        assert filtered["items"][0]["events"][0]["server_rate"] == 0.75
        assert first["early_rate"] > second["early_rate"]
        query["items"][0]["period"]["end"] = "2025-04-01T00:00:00Z"
        response = await handler.call(name="trend_origins", arguments=query)
        assert response["items"][0]["events"] == []
