"""Measure the actual query against an isolated synthetic database."""

import asyncio
from datetime import (
    UTC,
    datetime,
    timedelta,
)

import pytest
from ioc.database import isolated
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
)

from bootstrap.ioc.container import create_container
from modules.discord.application.api import (
    Filters,
    LexicalMode,
    Period,
    Source,
)
from modules.discord.infra.queries.search import SearchQueries


class PlanSession(AsyncSession):
    async def execute(self, statement, params=None, **kwargs):
        if "WITH eligible" in str(statement):
            plan = await super().execute(
                text("EXPLAIN (ANALYZE, BUFFERS) " + str(statement)), params
            )
            print("\n".join(plan.scalars()))

        return await super().execute(statement, params, **kwargs)


async def measure(
    *,
    monkeypatch: pytest.MonkeyPatch,
    database: str,
) -> None:
    container = create_container()

    try:
        engine = await container.get(AsyncEngine)
        assert engine.url.database == database

        async with PlanSession(engine) as session:
            for stmt in """
            INSERT INTO discord.guild VALUES (10,'one',1);
            INSERT INTO discord.channel(channel_id,guild_id,kind)
                VALUES (11,10,0);
            INSERT INTO discord.message(channel_id,message_id,author_id,
                first_seen_at,kind,first_source,content,reply_to_id)
            SELECT 11,i::bigint<<22,i%500+1,now(),0,1,
                CASE WHEN i%5000=0 THEN 'проверка уведомлений E_42%'
                    ELSE 'тест сообщения '||i END,
                CASE WHEN i%10=1 THEN (i-1)::bigint<<22 END
                FROM generate_series(1,200000) i;
            INSERT INTO discord.attachment
                SELECT 11,i::bigint<<22,i,16,1,'file'||i||'.png'
                FROM generate_series(10,200000,10) i;
            ANALYZE discord.message;
            ANALYZE discord.attachment;
            ANALYZE discord.channel
            """.split(";"):
                await session.execute(text(stmt))

            await compare(session=session)

    finally:
        await container.close()


async def compare(
    *,
    session: PlanSession,
) -> None:
    start = datetime(2015, 1, 1, tzinfo=UTC) + timedelta(milliseconds=99900)
    period = Period(
        start=start,
        end=start + timedelta(milliseconds=201),
    )
    queries = SearchQueries(session=session)

    for mode, query in [
        (LexicalMode.FTS, "уведомление"),
        (LexicalMode.EXACT, "E_42%"),
    ]:
        for filters in [Filters(), Filters(period=period)]:
            result = await queries.find(
                sources=frozenset(
                    {
                        Source(
                            guild_id=10,
                            channel_id=11,
                        )
                    }
                ),
                since_id=1,
                filters=filters,
                mode=mode,
                query=query,
                limit=20,
            )
            print(mode, len(result))
            assert len(result) == (1 if filters.period else 20)


if __name__ == "__main__":
    with pytest.MonkeyPatch.context() as patch:
        asyncio.run(
            isolated(
                monkeypatch=patch,
                scenario=measure,
            )
        )
