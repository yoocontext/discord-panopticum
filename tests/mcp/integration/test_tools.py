import asyncio
import math
import secrets
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
from ioc.database import isolated
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from bootstrap.ioc.container import create_container
from bootstrap.ioc.providers.modules.mcp import Endpoint
from modules.discord.application.api import Source
from modules.discord.application.interfaces.history_access import HistoryGrants
from modules.discord.infra.sdk.history import DiscordHistory
from modules.intelligence.application.contracts.embedding import Profile


def test_private_selections(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DISCORD__SOURCES", '{"10":[11,12]}')
    monkeypatch.setenv("DISCORD__READER_ID", "101")
    monkeypatch.setenv("DISCORD__RETENTION_DAYS", "36500")
    monkeypatch.setenv("DISCORD__ENABLED", "false")
    monkeypatch.setenv("EMBEDDING__ENABLED", "true")
    monkeypatch.setenv("EMBEDDING__SOURCES", '{"10":[11,12]}')
    monkeypatch.setenv("MCP__SOURCES", '{"10":[11]}')
    monkeypatch.setenv("ANALYTICS__ENABLED", "true")
    monkeypatch.setenv("MCP__TOKEN", secrets.token_urlsafe())
    asyncio.run(
        isolated(
            monkeypatch=monkeypatch,
            scenario=_exercise,
        )
    )


async def _seed(
    *,
    engine: AsyncEngine,
    profile: Profile,
) -> None:
    async with engine.begin() as conn:
        for stmt in """
            INSERT INTO discord.guild VALUES (10,'one',1);
            INSERT INTO discord.channel(channel_id,guild_id,kind,name)
                VALUES (11,10,0,'open'),(12,10,0,'hidden');
            INSERT INTO discord.message
                (channel_id,message_id,author_id,first_seen_at,kind,
                    first_source,content)
                SELECT 11,i,1,now(),0,1,
                    CASE WHEN i<=5 THEN 'postgres index query database'
                    ELSE 'guitar concert music album' END || ' example' || i
                FROM generate_series(1,10) i;
            INSERT INTO discord.message
                (channel_id,message_id,author_id,first_seen_at,kind,
                    first_source,content)
                VALUES (12,11,2,now(),0,1,'postgres secret')
        """.split(";"):
            await conn.execute(text(stmt))

        await conn.execute(
            text("""
            INSERT INTO intelligence.embedding
                (channel_id,message_id,profile,version,embedding)
            SELECT channel_id,message_id,:key,
                sha256(convert_to(content,'UTF8')),
                (CASE WHEN message_id<=5 THEN ARRAY[1.,0.]
                 ELSE ARRAY[0.,1.] END || array_fill(0.,ARRAY[766]))::vector
            FROM discord.message
        """),
            dict(key=profile.text_key),
        )


async def _exercise(
    *,
    monkeypatch: pytest.MonkeyPatch,
    database: str,
) -> None:
    sources = frozenset(
        {
            Source(
                guild_id=10,
                channel_id=11,
            )
        }
    )
    grants = AsyncMock(
        return_value=HistoryGrants(
            bot=sources,
            reader=sources,
        )
    )
    monkeypatch.setattr(DiscordHistory, "current", grants)
    container = create_container()

    try:
        engine = await container.get(AsyncEngine)
        assert engine.url.database == database
        await _seed(
            engine=engine,
            profile=await container.get(Profile),
        )
        endpoint = await container.get(Endpoint)
        url = f"http://127.0.0.1:{endpoint.port}/mcp"

        async with (
            endpoint.manager.run(),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=endpoint),
            ) as client,
        ):
            assert (await client.post(url)).status_code == 401
            client.headers["Authorization"] = endpoint.token.decode()
            blocked = await client.post(
                url,
                json={},
                headers={"Origin": "http://bad.invalid"},
            )

            assert blocked.status_code in (400, 403)

            async with (
                streamable_http_client(url, http_client=client) as (r, w, _),
                ClientSession(r, w) as session,
            ):
                await session.initialize()
                await _check(
                    session=session,
                    engine=engine,
                    grants=grants,
                )

    finally:
        await container.close()


async def _call(
    *,
    session: ClientSession,
    name: str,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    response = await session.call_tool(name, arguments=dict(items=items))
    data = response.structuredContent
    assert data and "items" in data, response
    assert "secret" not in str(data) and "hidden" not in str(data)

    return data


async def _check(
    *,
    session: ClientSession,
    engine: AsyncEngine,
    grants: AsyncMock,
) -> None:
    tools = (await session.list_tools()).tools
    assert len(tools) == 24
    assert "label_directions" not in {tool.name for tool in tools}
    assert "label_topics" not in {tool.name for tool in tools}
    for name in (
        "direction_details",
        "direction_evolution",
        "list_directions_for_review",
    ):
        result = await _call(
            session=session,
            name=name,
            items=[
                dict(
                    key="direction",
                    guild_id="10",
                    direction_id="1",
                    period=dict(
                        start="2025-01-01T00:00:00Z",
                        end="2026-01-01T00:00:00Z",
                    ),
                )
            ],
        )
        item = result["items"][0]
        assert item.get("topics", item["state"]) == "building"

    review = await _call(
        session=session,
        name="list_topics_for_review",
        items=[
            dict(
                key="review",
                guild_id="10",
                period=dict(
                    start="2025-01-01T00:00:00Z",
                    end="2026-01-01T00:00:00Z",
                ),
            )
        ],
    )
    assert review["items"][0]["state"] == "building"
    evolution = await _call(
        session=session,
        name="topic_evolution",
        items=[
            dict(
                key="trend",
                guild_id="10",
                topic_id="1",
                period=dict(
                    start="2025-01-01T00:00:00Z", end="2026-01-01T00:00:00Z"
                ),
            )
        ],
    )
    assert evolution["items"][0]["topics"] == "building"
    details = await _call(
        session=session,
        name="topic_details",
        items=[
            dict(
                key="topic",
                guild_id="10",
                topic_id="1",
                period=dict(
                    start="2025-01-01T00:00:00Z", end="2026-01-01T00:00:00Z"
                ),
            )
        ],
    )
    assert details["items"][0]["topics"] == "building"
    overview = await _call(
        session=session,
        name="server_overview",
        items=[
            dict(
                key="year",
                guild_id="10",
                period=dict(
                    start="2025-01-01T00:00:00Z",
                    end="2026-01-01T00:00:00Z",
                ),
            )
        ],
    )
    assert "totals" not in overview["items"][0]
    analytics = await _call(
        session=session,
        name="analytics_status",
        items=[
            dict(
                key="visible",
                guild_id="10",
            ),
            dict(
                key="other",
                guild_id="20",
            ),
        ],
    )
    visible_status, denied_status = analytics["items"]
    assert visible_status["state"] == "building"
    assert visible_status["activity"]["ready"] == []
    assert denied_status["error"] == "unavailable_or_stale"

    status = await _call(
        session=session,
        name="sync_status",
        items=[
            dict(
                key="visible",
                guild_id="10",
            ),
            dict(
                key="unknown",
                guild_id="20",
            ),
        ],
    )

    visible, unknown = status["items"]
    assert visible["channels"]["total"] == visible["channels"]["waiting"] == 1
    assert visible["entries"][0]["channel_id"] == "11"
    assert visible["pages"] == 0
    assert unknown["error"] == "unavailable_or_stale"

    channels = await _call(
        session=session,
        name="list_channels",
        items=[dict(key="list")],
    )
    assert len(channels["items"][0]["entries"]) == 1
    for tool, item in (
        ("list_servers", dict(key="a")),
        (
            "resolve_entities",
            dict(
                key="b",
                name="one",
            ),
        ),
    ):
        listing = await _call(
            session=session,
            name=tool,
            items=[item],
        )
        assert listing["items"][0]["entries"][0]["guild_id"] == "10"

    grants.reset_mock()
    hits = await _call(
        session=session,
        name="search_messages",
        items=[
            dict(
                key="a",
                query="postgres",
                mode="exact",
            ),
            dict(
                key="b",
                query="postgres",
                mode="fts",
            ),
        ],
    )
    assert grants.await_count == 2
    assert len(hits["messages"]) == 5
    items = [
        dict(
            key="a",
            guild_id="10",
            channel_id="11",
            message_id="1",
        ),
        dict(
            key="b",
            guild_id="10",
            channel_id="12",
            message_id="11",
        ),
    ]
    context = await _call(
        session=session,
        name="get_message_context",
        items=items,
    )
    assert "1" in context["messages"] and "error" in context["items"][1]
    result = await _call(
        session=session,
        name="select_messages",
        items=[
            dict(key="all"),
            dict(
                key="db",
                contains="postgres",
            ),
            dict(
                key="bad",
                message_ids=["11"],
            ),
        ],
    )
    all_rows, db, bad = result["items"]
    assert all_rows["size"] == 10 and db["indexed"] == 5 and "error" in bad
    assert result["coverage"]["history_incomplete"]
    period = dict(
        start="2015-01-01T00:00:00Z",
        end="2015-01-02T00:00:00Z",
    )

    for name in (
        "get_server_statistics",
        "get_activity_timeline",
        "compare_periods",
    ):
        args: dict[str, Any] = dict(
            key="period",
            guild_id="10",
            period=period,
        )

        if name == "compare_periods":
            args["previous"] = period

        report = await _call(
            session=session,
            name=name,
            items=[args],
        )
        assert report["items"][0]["messages"] == 10

    ref = db["selection_ref"]
    seed = dict(
        key="s",
        selection_ref=ref,
    )
    counts = await _call(
        session=session,
        name="aggregate",
        items=[dict(seed, by="day")],
    )
    bucket = counts["items"][0]["groups"][0]
    assert bucket["size"] == 5 and bucket["active_days"] == 1
    sample = await _call(
        session=session,
        name="sample_messages",
        items=[
            dict(
                key="one",
                selection_ref=bucket["selection_ref"],
                method="first",
                limit=1,
            )
        ],
    )
    assert list(sample["messages"]) == ["1"]
    pair = dict(seed, other_ref=all_rows["selection_ref"])
    comparison = await _call(
        session=session,
        name="compare",
        items=[pair],
    )
    assert math.isclose(comparison["items"][0]["centroid_cosine"], 2**-0.5)
    groups = await _call(
        session=session,
        name="cluster",
        items=[
            dict(
                key="c",
                selection_ref=all_rows["selection_ref"],
            )
        ],
    )
    assert groups["items"][0]["total_groups"] == 2
    similar = await _call(
        session=session,
        name="find_similar_messages",
        items=[seed],
    )
    assert set(similar["messages"]) == set(map(str, range(6, 11)))
    diff = await _call(
        session=session,
        name="select_messages",
        items=[dict(pair, operation="difference")],
    )
    assert diff["items"][0]["size"] == 0

    async with engine.begin() as conn:
        await conn.execute(
            text("""
            UPDATE discord.message SET content='edited' WHERE message_id=1
        """)
        )

    stale = await _call(
        session=session,
        name="sample_messages",
        items=[seed],
    )
    assert stale["items"][0]["error"] == "unavailable_or_stale"
    denied = HistoryGrants(
        bot=frozenset(),
        reader=frozenset(),
    )
    grants.side_effect = [grants.return_value, denied]
    interrupted = await _call(
        session=session,
        name="read_channel",
        items=[
            dict(
                key="page",
                guild_id="10",
                channel_id="11",
            )
        ],
    )
    assert interrupted["messages"] == {}
    grants.side_effect = None
    grants.return_value = denied
    revoked = await _call(
        session=session,
        name="get_message_context",
        items=items,
    )
    assert revoked["messages"] == {}
