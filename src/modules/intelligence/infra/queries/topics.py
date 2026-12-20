from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

describe = """
    WITH lines AS (
        SELECT t.message_id,t.channel_id,t.turn_id,m.content,
            CASE WHEN f.profile=b.profile THEN f.embedding END embedding
        FROM intelligence.turn_line t
        JOIN intelligence.analytics_build b ON b.id=t.build
        JOIN discord.message m USING(channel_id,message_id)
        JOIN intelligence.text_fact f USING(channel_id,message_id)
        WHERE t.build=:build AND t.discussion=:id
    ), terms AS (
        SELECT word FROM lines,
            regexp_split_to_table(lower(content),'[^[:alpha:]]+') word
        WHERE length(word)>=3 GROUP BY word
        ORDER BY count(*) DESC,word LIMIT :neighbors
    )
    INSERT INTO intelligence.discussion
        (build,id,channel_id,last_id,turns,center,anchors,terms)
    SELECT :build,:id,min(channel_id),max(message_id),count(DISTINCT turn_id),
        avg(embedding),ARRAY(SELECT embedding FROM lines
            WHERE embedding IS NOT NULL ORDER BY message_id LIMIT 3),
        ARRAY(SELECT word FROM terms)
    FROM lines HAVING count(*)>0
    RETURNING id
"""

# lexical matches and vector neighbors are bounded independently
assign = """
    WITH source AS MATERIALIZED (
        SELECT * FROM intelligence.discussion WHERE build=:build AND id=:id
            AND (cardinality(terms)>0 OR (turns>1 AND center IS NOT NULL))
    ), candidates AS (
        SELECT n.id FROM source s CROSS JOIN LATERAL (
            SELECT id FROM intelligence.discussion
            WHERE build=:build AND topic IS NOT NULL AND center IS NOT NULL
                AND s.center IS NOT NULL
            ORDER BY center <=> s.center LIMIT :neighbors
        ) n
        UNION
        SELECT n.id FROM source s CROSS JOIN LATERAL (
            SELECT id FROM intelligence.discussion
            WHERE build=:build AND topic IS NOT NULL AND terms && s.terms
            LIMIT :neighbors
        ) n
    ), scores AS (
        SELECT d.id,d.topic,1-(d.center <=> s.center) cosine,
            (SELECT max(1-(x <=> y))
                FROM unnest(s.anchors) x,unnest(d.anchors) y) support,
            (SELECT count(*) FROM unnest(d.terms) w
                WHERE w=ANY(s.terms)) common,
            least(cardinality(s.terms),cardinality(d.terms)) shorter,
            least(cardinality(s.anchors),cardinality(d.anchors)) evidence
        FROM candidates c JOIN intelligence.discussion d
            ON d.build=:build AND c.id=d.id CROSS JOIN source s
    ), winner AS (
        SELECT topic FROM scores WHERE (common>=2 AND common*2>=shorter)
            OR (cosine>=:threshold AND support>=:threshold
                AND (evidence>=2 OR common>0))
        ORDER BY common DESC,cosine DESC NULLS LAST,id LIMIT 1
    )
    UPDATE intelligence.discussion d SET topic=coalesce(
        (SELECT topic FROM winner),
        (SELECT CAST(:old AS bigint) WHERE NOT EXISTS (
            SELECT FROM intelligence.discussion
            WHERE build=:build AND topic=:old)),
        nextval('intelligence.topic_id'))
    FROM source s WHERE d.build=s.build AND d.id=s.id
"""


@dataclass(kw_only=True)
class Topics:
    session: AsyncSession

    async def match(
        self,
        *,
        build: int,
        limit: int,
        neighbors: int,
        threshold: float,
    ) -> int:
        rows = await self.session.execute(
            text("""
            SELECT id,old_topic FROM intelligence.topic_queue
            WHERE build=:build ORDER BY id LIMIT :limit FOR UPDATE
        """),
            dict(
                build=build,
                limit=limit,
            ),
        )
        batch = rows.all()

        for discussion, old in batch:
            params = dict(
                build=build,
                id=discussion,
                neighbors=neighbors,
                old=old,
                threshold=threshold,
            )
            current = await self.session.scalar(text(describe), params)

            if current is not None:
                await self.session.execute(text(assign), params)

        if batch:
            await self.session.execute(
                text("""
                DELETE FROM intelligence.topic_queue
                WHERE build=:build AND id=ANY(CAST(:ids AS bigint[]))
            """),
                dict(
                    build=build,
                    ids=[r[0] for r in batch],
                ),
            )

        return len(batch)
