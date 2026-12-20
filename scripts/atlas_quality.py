"""Evaluate the persistent catalogue against labelled fictional Atlas pairs."""

from datetime import (
    UTC,
    datetime,
)
from itertools import combinations
from pathlib import Path

from dishka import AsyncContainer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from topic_quality import classify

from modules.intelligence.application.interfaces.encoder import IEncoder


def examples(
    *,
    server: str,
) -> dict[int, tuple[int, str, set[str]]]:
    rows = {}
    author = 0
    selected = False

    for line in (
        Path("docs/rnd/atlas/fiction.txt")
        .read_text(encoding="utf-8")
        .splitlines()
    ):
        if not line:
            continue

        if not line[0].isdigit():
            selected = line.split()[0] == server
            author += 1
            continue

        if selected:
            stamp, labels, content = line.split(" ", 2)
            month, day = divmod(int(stamp), 100)
            at = datetime(2025, month, day, author, tzinfo=UTC)
            mid = (int(at.timestamp() * 1000) - 1420070400000) << 22
            assert mid not in rows
            rows[mid] = (author, content, set(labels.split(",")) - {"-"})

    assert rows

    return rows


async def atlas(
    *,
    container: AsyncContainer,
    engine: AsyncEngine,
    profile: str,
    server: str,
) -> None:
    rows = examples(server=server)
    encoder = await container.get(IEncoder)
    vectors = await encoder.texts(
        texts=[content for _, content, _ in rows.values()],
        query=False,
    )

    async with engine.begin() as conn:
        for stmt in """
            INSERT INTO discord.guild VALUES (10,'atlas',1);
            INSERT INTO discord.channel(channel_id,guild_id,kind)
                VALUES (11,10,0);
            INSERT INTO discord.channel_sync(channel_id,since_id,state,
                verified_at)
                VALUES(11,1,2,now())
        """.split(";"):
            await conn.execute(text(stmt))

        await conn.execute(
            text("""
            INSERT INTO discord.message
                (channel_id,message_id,author_id,first_seen_at,kind,
                    first_source,content)
            VALUES (11,:id,:author,now(),0,1,:content)
        """),
            [
                dict(id=mid, author=author, content=content)
                for mid, (author, content, _) in rows.items()
            ],
        )

        await conn.execute(
            text("""
            INSERT INTO intelligence.embedding
                (channel_id,message_id,version,profile,embedding)
            SELECT channel_id,message_id,sha256(convert_to(content,'UTF8')),
                :profile,CAST(:vector AS vector)
            FROM discord.message WHERE message_id=:id
        """),
            [
                dict(id=mid, vector=str(list(v)), profile=profile)
                for mid, v in zip(rows, vectors, strict=True)
            ],
        )

    labels = await classify(container=container, engine=engine)
    expected = {
        (i, j) for i, j in combinations(rows, 2) if rows[i][2] & rows[j][2]
    }
    predicted = {
        (i, j)
        for i, j in combinations(rows, 2)
        if i in labels and labels[i] == labels.get(j)
    }
    hits = len(expected & predicted)

    print(
        server,
        dict(
            messages=len(rows),
            hits=hits,
            predicted=len(predicted),
            expected=len(expected),
            precision=hits / len(predicted) if predicted else None,
            recall=hits / len(expected),
        ),
    )
