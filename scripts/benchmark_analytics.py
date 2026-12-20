"""Run from the repository root with PYTHONPATH=src:tests (Linux)."""

import argparse
import asyncio
import json
import resource
from datetime import UTC, datetime
from functools import partial
from statistics import median, quantiles
from time import perf_counter
from unittest.mock import AsyncMock, Mock

import pytest
from dishka import AsyncContainer
from ioc.database import isolated
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from bootstrap.ioc.container import create_container
from modules.discord.application.api import Source
from modules.discord.application.interfaces.history_access import HistoryGrants
from modules.discord.infra.sdk.history import DiscordHistory
from modules.intelligence.application.api import BuildCm, BuildUc
from modules.intelligence.application.contracts.embedding import Profile
from modules.intelligence.application.use_cases import analytics, build
from modules.mcp.delivery.api.v1.http.handlers import Handlers


async def seed(
    *,
    engine: AsyncEngine,
    profile: str,
) -> None:
    async with engine.begin() as conn:
        for stmt in """
            INSERT INTO discord.guild VALUES (10,'benchmark',1);
            INSERT INTO discord.channel(channel_id,guild_id,kind)
                VALUES (11,10,0);
            INSERT INTO discord.channel_sync(channel_id,since_id,state,
                verified_at)
                VALUES(11,1,2,now());
            INSERT INTO discord.message
                (channel_id,message_id,author_id,first_seen_at,kind,
                    first_source,content)
            SELECT 11,intelligence.day_id('2025-01-01')+((n*31536::bigint)<<22),
                1+n%100,now(),0,1,'alpha'||chr(97+slot)||' beta'||chr(97+slot)
            FROM generate_series(0,999999) n,
                LATERAL (SELECT (n*3650::bigint/1000000%10)::int slot) s;
            INSERT INTO intelligence.embedding
                (channel_id,message_id,version,profile,embedding)
            SELECT channel_id,message_id,sha256(convert_to(content,'UTF8')),
                :profile, (array_fill(0::real,ARRAY[ascii(substr(content,6,
                    1))-97])
                || ARRAY[1::real] ||
                array_fill(0::real,ARRAY[864-ascii(substr(content,6,
                    1))]))::vector
            FROM discord.message WHERE author_id IN (1,51);
            ANALYZE discord.message;
            ANALYZE intelligence.embedding
        """.split(";"):
            await conn.execute(text(stmt), dict(profile=profile))


async def publish(
    *,
    container: AsyncContainer,
    guild: int,
) -> None:
    while True:
        async with container() as request:
            job = await request.get(BuildUc)
            result = await job.act(command=BuildCm(guild_id=guild))
            print(result, flush=True)

            if not (result.processed or result.rebuilt):
                return


async def measure(
    *,
    container: AsyncContainer,
) -> None:
    timings = []
    args = dict(
        items=[
            dict(
                key="year",
                guild_id="10",
                period=dict(
                    start="2025-01-01T00:00:00Z", end="2026-01-01T00:00:00Z"
                ),
            )
        ]
    )

    for _ in range(21):
        start = perf_counter()

        async with container() as request:
            handler = await request.get(Handlers)
            data = await handler.call(name="server_overview", arguments=args)
            size = len(json.dumps(data, ensure_ascii=False).encode())

        timings.append(perf_counter() - start)
        item = data["items"][0]
        assert item["totals"]["messages"] == item["turns"] == 1000000
        assert len(item["top_topics"]) == 10 and len(item["timeline"]) == 12
        assert not data["messages"]

    print(
        dict(
            cold=timings[0],
            median=median(timings[1:]),
            p95=quantiles(timings[1:], n=20, method="inclusive")[18],
            response_bytes=size,
            process_peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        )
    )


async def benchmark(
    *,
    monkeypatch: pytest.MonkeyPatch,
    database: str,
    quality_only: bool,
    atlas_server: str | None,
) -> None:
    monkeypatch.setenv("DISCORD__SOURCES", '{"10":[11]}')
    monkeypatch.setenv("MCP__SOURCES", '{"10":[11]}')
    monkeypatch.setenv("DISCORD__READER_ID", "101")
    monkeypatch.setenv("DISCORD__RETENTION_DAYS", "36500")
    monkeypatch.setenv("ANALYTICS__DAYS", "366")
    monkeypatch.setenv("ANALYTICS__BATCH", "512")
    monkeypatch.setenv("ANALYTICS__ENABLED", "true")
    clock = Mock()
    clock.now.return_value = datetime(2026, 1, 1, tzinfo=UTC)
    monkeypatch.setattr(analytics, "datetime", clock)
    monkeypatch.setattr(build, "datetime", clock)
    sources = frozenset({Source(guild_id=10, channel_id=11)})
    grants = HistoryGrants(bot=sources, reader=sources)
    monkeypatch.setattr(
        DiscordHistory, "current", AsyncMock(return_value=grants)
    )
    container = create_container()

    try:
        engine = await container.get(AsyncEngine)
        assert engine.url.database == database
        profile = await container.get(Profile)

        if atlas_server:
            from atlas_quality import atlas

            await atlas(
                container=container,
                engine=engine,
                profile=profile.text_key,
                server=atlas_server,
            )

            return

        if quality_only:
            from topic_quality import quality

            await quality(
                container=container, engine=engine, profile=profile.text_key
            )
            return

        start = perf_counter()
        await seed(engine=engine, profile=profile.text_key)
        print(dict(seed_seconds=perf_counter() - start), flush=True)
        start = perf_counter()
        await publish(container=container, guild=10)
        print(dict(build_seconds=perf_counter() - start), flush=True)
        await measure(container=container)

    finally:
        await container.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--quality", action="store_true")
    mode.add_argument("--atlas", choices=("Маяк", "Искра"))
    options = parser.parse_args()

    with pytest.MonkeyPatch.context() as patch:
        asyncio.run(
            isolated(
                monkeypatch=patch,
                scenario=partial(
                    benchmark,
                    quality_only=options.quality,
                    atlas_server=options.atlas,
                ),
            )
        )
