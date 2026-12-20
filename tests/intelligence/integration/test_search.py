import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock

import pytest
from ioc.database import isolated
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from bootstrap.ioc.container import create_container
from modules.discord.application.interfaces.history_access import HistoryGrants
from modules.discord.delivery.api.v1.events.gateway import Bot
from modules.discord.infra.sdk.history import DiscordHistory
from modules.intelligence.application.api import (
    ContextCm,
    ContextUc,
    FileKind,
    Filters,
    Period,
    Reason,
    SearchCm,
    SearchMode,
    SearchUc,
    SemanticUnavailableError,
    Source,
)


def test_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DISCORD__SOURCES", '{"10":[11,12],"20":[21]}')
    monkeypatch.setenv("DISCORD__READER_ID", "101")
    monkeypatch.setenv("DISCORD__ENABLED", "false")
    monkeypatch.setenv("EMBEDDING__ENABLED", "false")
    monkeypatch.setenv("DISCORD__MESSAGE_CONTENT", "true")
    monkeypatch.setenv("DISCORD__RETENTION_DAYS", "36500")
    asyncio.run(
        isolated(
            monkeypatch=monkeypatch,
            scenario=_exercise,
        )
    )


async def _seed(
    *,
    engine: AsyncEngine,
) -> None:
    async with engine.begin() as conn:
        for stmt in """
            INSERT INTO discord.guild VALUES (10,'one',1),(20,'two',1);
            INSERT INTO discord.channel(channel_id,guild_id,parent_id,kind)
                VALUES (11,10,null,0),(12,10,11,11),(21,20,null,0);
            INSERT INTO discord.channel_sync(channel_id,since_id,state)
                VALUES (12,1,2);
            INSERT INTO discord.forum_tag VALUES (88,11,'devices');
            INSERT INTO discord.thread_tag VALUES (12,88);
            INSERT INTO discord.message
                (channel_id,message_id,author_id,first_seen_at,kind,
                    first_source,content,reply_to_id)
                VALUES (12,1,1,now(),0,1,'проверка уведомлений E_42%',NULL),
                    (12,2,1,now(),0,1,'7',NULL),
                    (12,3,3,now(),19,1,NULL,1),
                    (21,4,1,now(),19,1,'E_42%',1),
                    (11,5,1,now(),0,1,'EX42abc',NULL),
                    (11,6,2,now(),0,1,'',NULL),
                    (12,999999999999,2,now(),19,1,'поздно',1);
            INSERT INTO discord.attachment VALUES
                (11,6,46,16,1,'photo_7.png'),
                (12,1,44,12,1,'E_42%.png'),(12,1,45,21,3,'E_42%.mp4');
            INSERT INTO discord.message_pin VALUES (12,1,NULL);
            INSERT INTO discord.message
                (channel_id,message_id,author_id,first_seen_at,kind,
                    first_source,content,reply_to_id)
                SELECT 11,(i*30000::bigint+(i>36)::int)<<22,1,now(),0,1,
                    i::text,CASE WHEN i=38 THEN 5 END
                FROM generate_series(1,39) i
        """.split(";"):
            await conn.execute(text(stmt))


async def _access(
    *,
    sources: frozenset[Source],
    reader_id: int,
) -> HistoryGrants:
    allowed = frozenset(s for s in sources if s.guild_id == 10)

    return HistoryGrants(
        bot=allowed,
        reader=allowed,
    )


async def _exercise(
    *,
    monkeypatch: pytest.MonkeyPatch,
    database: str,
) -> None:
    monkeypatch.setattr(
        DiscordHistory, "current", AsyncMock(side_effect=_access)
    )
    monkeypatch.setattr(Bot, "is_ready", Mock(return_value=True))
    container = create_container()

    try:
        engine = await container.get(AsyncEngine)
        assert engine.url.database == database
        await _seed(engine=engine)
        client = await container.get(Bot)
        await client.on_ready()

        async with container() as request:
            search = await request.get(SearchUc)
            context = await request.get(ContextUc)
            await _lookup(search=search)
            await _context(context=context)
            await _changes(
                search=search,
                context=context,
                engine=engine,
            )

            denied = HistoryGrants(
                bot=frozenset(),
                reader=frozenset(),
            )
            monkeypatch.setattr(
                DiscordHistory,
                "current",
                AsyncMock(
                    side_effect=[
                        await _access(
                            sources=frozenset(
                                {
                                    Source(
                                        guild_id=10,
                                        channel_id=12,
                                    )
                                }
                            ),
                            reader_id=101,
                        ),
                        denied,
                        denied,
                    ],
                ),
            )
            result = await search.act(
                command=SearchCm(
                    query="7",
                    mode=SearchMode.EXACT,
                    filters=Filters(thread_ids=frozenset({12})),
                )
            )
            assert not result.matches
            hidden = await context.act(
                command=ContextCm(
                    source=Source(
                        guild_id=10,
                        channel_id=12,
                    ),
                    message_id=2,
                )
            )
            assert not hidden.lines

    finally:
        await container.close()


async def _lookup(
    *,
    search: SearchUc,
) -> None:
    result = await search.act(
        command=SearchCm(
            query="E_42%",
            mode=SearchMode.EXACT,
        )
    )
    (hit,) = result.matches
    assert hit.file_ids == (44, 45) and hit.text_match
    assert hit.record.jump_url == "https://discord.com/channels/10/12/1"
    result = await search.act(
        command=SearchCm(
            query="уведомление",
            mode=SearchMode.FTS,
            filters=Filters(
                guild_ids=frozenset({10}),
                channel_ids=frozenset({11}),
                thread_ids=frozenset({12}),
                author_id=1,
                pinned=True,
                has_files=True,
                has_replies=True,
                filename=".png",
                file_kind=FileKind.IMAGE,
                tag_id=88,
            ),
        )
    )
    assert [h.record.message.message_id for h in result.matches] == [1]
    result = await search.act(
        command=SearchCm(
            query="E_42%.png",
            mode=SearchMode.EXACT,
            filters=Filters(file_kind=FileKind.VIDEO),
        )
    )
    assert not result.matches

    result = await search.act(
        command=SearchCm(
            query="photo_7.png",
            mode=SearchMode.EXACT,
        )
    )
    (photo,) = result.matches
    assert photo.file_ids == (46,) and not photo.text_match
    assert photo.record.message.content == ""

    with pytest.raises(SemanticUnavailableError):
        await search.act(
            command=SearchCm(
                query="уведомление",
                mode=SearchMode.SEMANTIC,
            )
        )


async def _context(
    *,
    context: ContextUc,
) -> None:
    source = Source(
        guild_id=10,
        channel_id=11,
    )
    result = await context.act(
        command=ContextCm(
            source=source,
            message_id=30000 << 22,
        )
    )
    assert [
        v.record.message.content
        for v in result.lines
        if Reason.UTTERANCE in v.reasons
    ] == [str(i) for i in range(2, 37)]
    result = await context.act(
        command=ContextCm(
            source=source,
            message_id=(37 * 30000 + 1) << 22,
        )
    )
    assert all(Reason.UTTERANCE not in v.reasons for v in result.lines)
    result = await context.act(
        command=ContextCm(
            source=source,
            message_id=(38 * 30000 + 1) << 22,
        )
    )
    assert result.lines[0].reasons == {Reason.PARENT}
    assert result.lines[-1].reasons == {Reason.UTTERANCE, Reason.NEIGHBOR}
    result = await context.act(
        command=ContextCm(
            source=Source(
                guild_id=10,
                channel_id=12,
            ),
            message_id=1,
        )
    )
    assert result.lines[-1].reasons == {Reason.REPLY}
    assert len(result.lines) == 3 and result.incomplete


async def _changes(
    *,
    search: SearchUc,
    context: ContextUc,
    engine: AsyncEngine,
) -> None:
    start = datetime(2015, 1, 1, tzinfo=UTC)
    command = SearchCm(
        query="E_42%",
        mode=SearchMode.EXACT,
        filters=Filters(has_replies=True),
    )
    result = await search.act(
        command=SearchCm(
            query="E_42%",
            mode=SearchMode.EXACT,
            filters=Filters(
                has_replies=True,
                period=Period(
                    start=start,
                    end=start + timedelta(milliseconds=1),
                ),
            ),
        )
    )
    assert not result.matches

    async with engine.begin() as conn:
        await conn.execute(
            text("""
            DELETE FROM discord.message WHERE message_id=999999999999
        """)
        )
        await conn.execute(
            text("""
            INSERT INTO discord.sync_gap
                (guild_id,channel_id,from_at,until_at,reason,scope)
            VALUES (10,11,'2015-01-01 00:00:40Z','2015-01-01 00:00:45Z',1,1)
        """)
        )

    assert not (await search.act(command=command)).matches
    gap = await context.act(
        command=ContextCm(
            source=Source(
                guild_id=10,
                channel_id=11,
            ),
            message_id=30000 << 22,
        )
    )
    assert gap.incomplete and len(gap.lines) == 3

    async with engine.begin() as conn:
        await conn.execute(
            text("""
            UPDATE discord.message SET content='edited' WHERE message_id=1
        """)
        )
        await conn.execute(text("DELETE FROM discord.attachment"))

    for mode, query in [
        (SearchMode.EXACT, "photo_7.png"),
        (SearchMode.EXACT, "E_42%"),
        (SearchMode.FTS, "уведомление"),
    ]:
        result = await search.act(
            command=SearchCm(
                query=query,
                mode=mode,
            )
        )
        assert not result.matches
