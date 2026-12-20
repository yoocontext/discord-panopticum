"""Compare local monthly runs and persistent ids on the step 01 fixture."""

from collections import Counter
from itertools import combinations

from dishka import AsyncContainer
from intelligence.integration.test_analytics import seed_year, year
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from modules.intelligence.application.api import BuildCm, BuildUc
from modules.intelligence.application.contracts.selection import Point
from modules.intelligence.application.services.geometry import clusters


def scores(*, points: list[Point], labels: dict[int, str]) -> dict[str, float]:
    gold = {p.id: p.at.hour for p in points if p.at.hour != 2}
    expected = {(i, j) for i, j in combinations(gold, 2) if gold[i] == gold[j]}
    predicted = {
        (i, j)
        for i, j in combinations(sorted(labels), 2)
        if labels[i] == labels[j]
    }
    hits = len(expected & predicted)
    months: dict[tuple[int, int], Counter[str]] = {}

    for p in points:
        if p.id in gold:
            votes = months.setdefault((gold[p.id], p.at.month), Counter())

            if p.id in labels:
                votes[labels[p.id]] += 1

    histories: dict[int, list[str | None]] = {}

    for (topic, _), votes in months.items():
        dominant = votes.most_common(1)[0][0] if votes else None
        histories.setdefault(topic, []).append(dominant)

    pairs = [(a, b) for ids in histories.values() for a, b in zip(ids, ids[1:])]

    return dict(
        precision=hits / len(predicted) if predicted else 0,
        recall=hits / len(expected),
        noise=1 - len(labels) / len(points),
        stable=sum(a is not None and a == b for a, b in pairs) / len(pairs),
    )


async def classify(
    *, container: AsyncContainer, engine: AsyncEngine
) -> dict[int, str]:
    async with container() as request:
        job = await request.get(BuildUc)
        await job.act(command=BuildCm(guild_id=10))

    async with engine.connect() as conn:
        rows = await conn.execute(
            text("""
            SELECT t.message_id,d.topic FROM intelligence.turn_line t
            JOIN intelligence.discussion d ON d.id=t.discussion AND
                d.build=t.build
            WHERE d.topic IS NOT NULL AND t.channel_id=11
        """)
        )

        return {mid: str(topic) for mid, topic in rows}


async def quality(
    *, container: AsyncContainer, engine: AsyncEngine, profile: str
) -> None:
    points = [p for p in year() if p.record.source.channel_id == 11]
    local: dict[int, str] = {}

    for month in range(1, 13):
        window = [p for p in points if p.at.month == month]

        for group, members in clusters(points=window).items():
            local.update({p.id: f"{month}:{group}" for p in members})

    await seed_year(engine=engine)

    async with engine.begin() as conn:
        await conn.execute(
            text("""
            INSERT INTO intelligence.embedding
                (channel_id,message_id,version,profile,embedding)
            SELECT channel_id,message_id,sha256(convert_to(content,'UTF8')),
                :profile,CAST(:vector AS vector)
            FROM discord.message WHERE message_id=:mid
        """),
            [
                dict(
                    mid=p.id,
                    profile=profile,
                    vector=str(list(p.vector) + [0] * 764),
                )
                for p in points
                if p.vector
            ],
        )

    current = await classify(container=container, engine=engine)
    print("monthly", scores(points=points, labels=local))
    print("persistent", scores(points=points, labels=current))

    async with engine.begin() as conn:
        # drop every fourth message, including some discussion starts
        await conn.execute(
            text("""
            DELETE FROM discord.message WHERE message_id=ANY(CAST(:ids AS
                bigint[]))
        """),
            dict(ids=[p.id for p in points[3::4]]),
        )

    reduced = await classify(container=container, engine=engine)
    remaining = [p for i, p in enumerate(points) if i % 4 != 3]
    retained = [p.id for p in remaining if p.id in current]
    print("75%", scores(points=remaining, labels=reduced))
    print(
        "same id",
        sum(current[i] == reduced.get(i) for i in retained) / len(retained),
    )
