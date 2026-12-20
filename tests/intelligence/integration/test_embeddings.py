import asyncio
from datetime import (
    UTC,
    datetime,
)
from unittest.mock import AsyncMock

import pytest
from ioc.database import isolated
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
)

from bootstrap.ioc.container import create_container
from modules.discord.application.api import (
    Attachment,
    FileKind,
    Message,
    Source,
)
from modules.discord.application.contracts.history import Origin
from modules.discord.application.interfaces.history_access import HistoryGrants
from modules.discord.application.interfaces.queries.history import (
    IHistoryQueries,
)
from modules.discord.infra.sdk.history import DiscordHistory
from modules.intelligence.application.api import (
    Filters,
    IndexCm,
    IndexUc,
    Material,
    SearchCm,
    SearchMode,
    SearchUc,
)
from modules.intelligence.infra.embedding.gemma import Gemma


def test_reconcile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DISCORD__SOURCES", '{"10":[11,12]}')
    monkeypatch.setenv("DISCORD__ENABLED", "false")
    monkeypatch.setenv("DISCORD__READER_ID", "101")
    monkeypatch.setenv("DISCORD__MESSAGE_CONTENT", "true")
    monkeypatch.setenv("DISCORD__RETENTION_DAYS", "36500")
    monkeypatch.setenv("EMBEDDING__ENABLED", "true")
    monkeypatch.setenv("EMBEDDING__SOURCES", '{"10":[11,12]}')
    monkeypatch.setenv("EMBEDDING__PAGE_SIZE", "2")
    monkeypatch.setenv("EMBEDDING__MAX_BYTES", "32")
    asyncio.run(
        isolated(
            monkeypatch=monkeypatch,
            scenario=_exercise,
        )
    )


class Encoder:
    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.resume = asyncio.Event()
        self.docs: list[str] = []
        self.files: list[bytes] = []

    async def texts(
        self,
        *,
        texts: list[str],
        query: bool,
    ) -> list[tuple[float, ...]]:
        if not query:
            self.docs.extend(texts)

            if "race" in texts:
                self.started.set()
                await self.resume.wait()

        return [(1.0,) + (0.0,) * 767 for _ in texts]

    async def visual(
        self,
        *,
        data: bytes,
        video: bool,
    ) -> tuple[float, ...]:
        self.files.append(data)

        return (0.0, 1.0) + (0.0,) * 766


async def _seed(
    *,
    engine: AsyncEngine,
) -> None:
    async with engine.begin() as conn:
        for stmt in """
            INSERT INTO discord.guild VALUES (10,'one',1);
            INSERT INTO discord.channel(channel_id,guild_id,kind)
                VALUES (11,10,0),(12,10,0);
            INSERT INTO discord.message
                (channel_id,message_id,author_id,first_seen_at,kind,
                    first_source,content)
                VALUES (11,1,1,now(),0,1,'race'),
                    (11,2,2,now(),0,1,'album'),
                    (11,3,3,now(),0,1,'delete me'),
                    (12,4,4,now(),0,1,'outside');
            INSERT INTO discord.attachment VALUES
                (11,2,44,1,1,'a.png'),(11,2,45,1,1,'b.png'),
                (11,3,46,99,3,'big.mp4'),
                (11,3,47,10,2,'audio.wav')
        """.split(";"):
            await conn.execute(text(stmt))


async def _check(
    *,
    sources: frozenset[Source],
    reader_id: int,
) -> HistoryGrants:
    allowed = frozenset(s for s in sources if s.channel_id == 11)

    return HistoryGrants(
        bot=allowed,
        reader=allowed,
    )


async def _exercise(
    *,
    monkeypatch: pytest.MonkeyPatch,
    database: str,
) -> None:
    encoder = Encoder()
    monkeypatch.setattr(Gemma, "texts", encoder.texts)
    monkeypatch.setattr(Gemma, "visual", encoder.visual)
    channel = AsyncMock(side_effect=_check)
    monkeypatch.setattr(DiscordHistory, "current", channel)
    media = AsyncMock(side_effect=[b"a", b"b"])
    monkeypatch.setattr(DiscordHistory, "media", media)
    container = create_container()

    try:
        engine = await container.get(AsyncEngine)
        assert engine.url.database == database
        await _seed(engine=engine)

        async with container() as request:
            index = await request.get(IndexUc)
            task = asyncio.create_task(index.act(command=IndexCm()))

            async with asyncio.timeout(5):
                await encoder.started.wait()

            assert all(
                all(s.channel_id == 11 for s in call.kwargs["sources"])
                for call in channel.await_args_list
            )

            async with engine.begin() as conn:
                await conn.execute(
                    text("""
                    UPDATE discord.message SET content='current'
                    WHERE message_id=1
                """)
                )

            assert media.await_count == 2
            encoder.resume.set()
            assert (await task).saved == 3
            assert encoder.files == [b"a", b"b"]
            search = await request.get(SearchUc)
            command = SearchCm(
                query="find",
                mode=SearchMode.SEMANTIC,
            )
            result = await search.act(command=command)
            assert result.missing == 3 and result.unsupported == 1
            (hit,) = result.matches
            assert hit.file_ids == (44, 45) and hit.text_match
            assert hit.record.message.message_id == 2
            assert (await index.act(command=IndexCm())).failed == 2
            assert media.await_count == 2

        async with engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM discord.message WHERE message_id=3")
            )

    finally:
        await container.close()

    await _restart(
        encoder=encoder,
        monkeypatch=monkeypatch,
    )


async def _restart(
    *,
    encoder: Encoder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container = create_container()

    try:
        async with container() as request:
            index = await request.get(IndexUc)
            search = await request.get(SearchUc)
            assert (await index.act(command=IndexCm())).done
            assert (await index.act(command=IndexCm())).saved == 1
            assert encoder.docs == ["race", "album", "delete me", "current"]
            command = SearchCm(
                query="find",
                mode=SearchMode.SEMANTIC,
            )
            result = await search.act(command=command)
            assert not result.missing
            assert [m.record.message.message_id for m in result.matches] == [
                2,
                1,
            ]

            queries = await request.get(IHistoryQueries)
            session = await request.get(AsyncSession)

            async with session.begin():
                await queries.write(
                    source=Source(
                        guild_id=10,
                        channel_id=11,
                    ),
                    messages=(
                        Message(
                            message_id=2,
                            author_id=2,
                            content="edited",
                            attachments=(
                                Attachment(
                                    attachment_id=45,
                                    size=1,
                                    filename="b.png",
                                    kind=FileKind.IMAGE,
                                ),
                            ),
                        ),
                    ),
                    deleted=frozenset(),
                    revisions={2: 1},
                    origin=Origin.GATEWAY,
                    at=datetime.now(UTC),
                )

            result = await search.act(command=command)
            assert result.missing == 1
            assert result.matches[0].record.message.message_id == 1
            album = result.matches[1]
            assert album.best_file == 45 and album.file_ids == (45,)
            assert not album.text_match
            assert (await index.act(command=IndexCm(hint=(11, 2)))).saved == 1
            assert encoder.docs[-1] == "edited" and len(encoder.files) == 2
            filtered = await search.act(
                command=SearchCm(
                    query="find",
                    mode=SearchMode.SEMANTIC,
                    filters=Filters(author_id=2),
                    materials=frozenset({Material.IMAGE}),
                )
            )
            assert (
                len(filtered.matches) == 1
                and filtered.matches[0].best_file == 45
            )

            async with session.begin():
                await session.execute(
                    text("""
                    UPDATE discord.message SET content='changed'
                    WHERE channel_id=11 AND message_id IN (1,2)
                    """)
                )

            hints = IndexCm(
                hint=(11, 2),
                related=frozenset({1}),
            )
            assert (await index.act(command=hints)).saved == 2
            assert encoder.docs[-2:] == ["changed", "changed"]

            monkeypatch.setattr(
                DiscordHistory,
                "current",
                AsyncMock(
                    return_value=HistoryGrants(
                        bot=frozenset(),
                        reader=frozenset(),
                    )
                ),
            )
            assert not (await search.act(command=command)).matches

    finally:
        await container.close()
