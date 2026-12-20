from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from modules.intelligence.application.contracts.analytics import (
    Overview,
    boundary,
)
from modules.intelligence.application.contracts.excerpts import Quote
from modules.intelligence.infra.queries.mappers import excerpts as mapper

# draw discussions first so longer conversations get no extra weight
sample_sql = """
    WITH eligible AS MATERIALIZED (
        SELECT d.topic,t.discussion,t.turn_id
        FROM intelligence.discussion d JOIN intelligence.turn_line t
          ON t.build=d.build AND t.discussion=d.id
        WHERE d.build=:build AND ( (NOT :direction AND d.topic=:topic)
            OR (:direction AND d.topic IN (
                SELECT topic FROM intelligence.direction_member
                WHERE build=:build AND direction=:topic)))
            AND d.last_id>=:lo AND d.id<:hi
            AND t.turn_id>=:lo AND t.turn_id<:hi
        GROUP BY d.topic,t.discussion,t.turn_id HAVING max(t.message_id)<:hi
    ), picked AS (
        SELECT discussion,md5(concat(CAST(:seed AS bigint),'d',discussion))
            draw,
            row_number() OVER (PARTITION BY topic ORDER BY
                md5(concat(CAST(:seed AS bigint),'d',discussion)),discussion)
                    round
        FROM eligible GROUP BY topic,discussion ORDER BY round,draw,discussion
            LIMIT :pool
    ), numbered AS (
        SELECT e.*,p.draw,p.round,
            row_number() OVER (PARTITION BY discussion ORDER BY turn_id) n,
            count(*) OVER (PARTITION BY discussion) total,
            md5(concat(CAST(:seed AS bigint),'t',turn_id)) toss
        FROM eligible e JOIN picked p USING(discussion)
    ), focus AS (
        SELECT DISTINCT ON (discussion) discussion,n AS focal,
            greatest(1,least(n-CAST(:width AS int)/2,total-:width+1)) AS start_n
        FROM numbered ORDER BY discussion,toss
    ), chunks AS (
        SELECT n.*,n.n=f.focal focal,
            floor((n.n-f.start_n)::numeric/:width) part
        FROM numbered n JOIN focus f USING(discussion)
    ), ordered AS (
        SELECT *,count(*) OVER () available,
            dense_rank() OVER (ORDER BY abs(part),part,round,draw,discussion)
                chunk
        FROM chunks
    ), rest AS (
        SELECT * FROM ordered ORDER BY chunk,n OFFSET :skipped
    ), page AS (
        SELECT *,first_value(part) OVER (ORDER BY chunk,n) first_part,
            min(chunk) OVER () first_chunk
        FROM rest
    ), excerpt AS (
        SELECT * FROM page WHERE part=first_part AND chunk<first_chunk+:samples
    ), lines AS (
        SELECT e.available,e.chunk,e.topic,e.focal,t.*,m.reply_to_id,
            m.author_id,
            m.content,
            sum(octet_length(m.content)+160) OVER (PARTITION BY t.turn_id) size
        FROM excerpt e JOIN intelligence.turn_line t
            ON t.build=:build AND t.turn_id=e.turn_id
        JOIN discord.message m USING(channel_id,message_id)
    )
    SELECT l.available,l.topic,l.discussion,l.channel_id,l.turn_id,l.message_id,
        l.reply_to_id,
        l.author_id,coalesce(u.nick,u.global_name,u.username) AS name,
        CASE WHEN l.size<=:budget THEN l.content END content,l.focal
    FROM lines l JOIN intelligence.analytics_build b ON l.build=b.id
    LEFT JOIN discord.member u ON u.guild_id=b.guild_id AND
        u.user_id=l.author_id
    WHERE l.size<=:budget OR l.turn_id=l.message_id
    ORDER BY l.chunk,l.discussion,l.message_id
"""


@dataclass(kw_only=True)
class Excerpts:
    session: AsyncSession
    samples: int
    width: int
    budget: int

    async def sample(
        self,
        *,
        build: int,
        topic: int,
        window: Overview,
        seed: int,
        direction: bool = False,
    ) -> list[Quote]:
        quotes, _ = await self.page(
            build=build,
            topic=topic,
            window=window,
            seed=seed,
            skipped=0,
            direction=direction,
            first_only=True,
        )

        return quotes

    async def page(
        self,
        *,
        build: int,
        topic: int,
        window: Overview,
        seed: int,
        direction: bool = False,
        skipped: int,
        first_only: bool = False,
    ) -> tuple[list[Quote], int]:
        rows = await self.session.execute(
            text(sample_sql),
            dict(
                build=build,
                direction=direction,
                topic=topic,
                lo=boundary(at=window.period.start),
                hi=boundary(at=window.period.end),
                seed=seed,
                pool=self.samples if first_only else None,
                skipped=skipped,
                width=self.width,
                samples=self.samples,
                budget=self.budget,
            ),
        )

        data = rows.mappings().all()

        return [mapper.quote(row=row) for row in data], data[
            0
        ].available if data else 0
