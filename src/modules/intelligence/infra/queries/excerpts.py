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
        SELECT t.discussion,t.turn_id
        FROM intelligence.discussion d JOIN intelligence.turn_line t
          ON t.build=d.build AND t.discussion=d.id
        WHERE d.build=:build AND d.topic=:topic
            AND d.last_id>=:lo AND d.id<:hi
            AND t.turn_id>=:lo AND t.turn_id<:hi
        GROUP BY t.discussion,t.turn_id HAVING max(t.message_id)<:hi
    ), picked AS (
        SELECT discussion,md5(concat(CAST(:seed AS bigint),'d',discussion)) draw
        FROM eligible GROUP BY discussion ORDER BY draw LIMIT :samples
    ), numbered AS (
        SELECT e.*,p.draw,
            row_number() OVER (PARTITION BY discussion ORDER BY turn_id) n,
            count(*) OVER (PARTITION BY discussion) total,
            md5(concat(CAST(:seed AS bigint),'t',turn_id)) toss
        FROM eligible e JOIN picked p USING(discussion)
    ), focus AS (
        SELECT DISTINCT ON (discussion) discussion,n AS focal,
            greatest(1,least(n-CAST(:width AS int)/2,total-:width+1)) AS start_n
        FROM numbered ORDER BY discussion,toss
    ), excerpt AS (
        SELECT n.*,n.n=f.focal focal
        FROM numbered n JOIN focus f USING(discussion)
        WHERE n.n>=f.start_n AND n.n<f.start_n+:width
    ), lines AS (
        SELECT e.draw,e.focal,t.*,m.reply_to_id,m.author_id,m.content,
            sum(octet_length(m.content)+160) OVER (PARTITION BY t.turn_id) size
        FROM excerpt e JOIN intelligence.turn_line t
            ON t.build=:build AND t.turn_id=e.turn_id
        JOIN discord.message m USING(channel_id,message_id)
    )
    SELECT l.discussion,l.channel_id,l.turn_id,l.message_id,l.reply_to_id,
        l.author_id,coalesce(u.nick,u.global_name,u.username) AS name,
        CASE WHEN l.size<=:budget THEN l.content END content,l.focal
    FROM lines l JOIN intelligence.analytics_build b ON l.build=b.id
    LEFT JOIN discord.member u ON u.guild_id=b.guild_id AND
        u.user_id=l.author_id
    WHERE l.size<=:budget OR l.turn_id=l.message_id
    ORDER BY l.draw,l.message_id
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
    ) -> list[Quote]:
        rows = await self.session.execute(
            text(sample_sql),
            dict(
                build=build,
                topic=topic,
                lo=boundary(at=window.period.start),
                hi=boundary(at=window.period.end),
                seed=seed,
                width=self.width,
                samples=self.samples,
                budget=self.budget,
            ),
        )

        return [mapper.quote(row=row) for row in rows.mappings()]
