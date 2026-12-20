from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from modules.intelligence.application.contracts.analytics import AnalyticsPolicy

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
            regexp_split_to_table(regexp_replace(lower(content),
                'https?://[^[:space:]]+|<[^>]+>', ' ', 'g'),
                '[^[:alpha:]]+') word
        WHERE length(word)>=3 GROUP BY word
        ORDER BY count(*) DESC,word LIMIT :neighbors
    )
    INSERT INTO intelligence.discussion
        (build,id,channel_id,last_id,turns,center,anchors,terms)
    SELECT :build,:id,min(channel_id),max(message_id),count(DISTINCT turn_id),
        avg(l2_normalize(embedding)),ARRAY(
            SELECT DISTINCT ON (part) embedding FROM (
                SELECT l2_normalize(embedding) embedding,message_id,
                    ntile(3) OVER (ORDER BY message_id) part
                FROM lines WHERE embedding IS NOT NULL
            ) thirds ORDER BY part,message_id),
        ARRAY(SELECT word FROM terms)
    FROM lines HAVING count(*)>0
    RETURNING id
"""

# compare against the oldest surviving discussion too, so a sequence
# of locally plausible matches cannot drift away from the original topic.
# centering only affects scoring, preserving the raw cosine index.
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
    ), background AS MATERIALIZED (
        SELECT avg(center) origin FROM (
            SELECT center FROM intelligence.discussion
            WHERE build=:build AND id<:id
            ORDER BY id DESC LIMIT :background
        ) recent
    ), members AS MATERIALIZED (
        SELECT d.id,d.topic,first_seen.id root
        FROM candidates c JOIN intelligence.discussion d
            ON d.build=:build AND c.id=d.id
        CROSS JOIN LATERAL (
            SELECT id FROM intelligence.discussion
            WHERE build=:build AND topic=d.topic ORDER BY id LIMIT 1
        ) first_seen
    ), scores AS MATERIALIZED (
        SELECT d.id,1-(d.center <=> s.center) cosine,
            1-((d.center-origin) <=> (s.center-origin)) contrast,
            (SELECT least(count(DISTINCT x.i),count(DISTINCT y.i))
                FROM unnest(s.anchors) WITH ORDINALITY x(v,i),
                    unnest(d.anchors) WITH ORDINALITY y(v,i)
                WHERE 1-(x.v <=> y.v)>=:threshold
                    AND 1-((x.v-origin) <=> (y.v-origin))
                        BETWEEN :contrast AND 1.0) support,
            (SELECT count(*) FROM unnest(d.terms) w
                WHERE w=ANY(s.terms)) common,
            s.id=s.last_id AND d.id=d.last_id AS singles,
            least(cardinality(s.terms),cardinality(d.terms)) shorter,
            greatest(cardinality(s.terms),cardinality(d.terms)) longer,
            least(cardinality(s.anchors),cardinality(d.anchors)) evidence
        FROM (SELECT id FROM members UNION SELECT root FROM members) c
        JOIN intelligence.discussion d ON d.build=:build AND c.id=d.id
        CROSS JOIN source s CROSS JOIN background
    ), accepted AS (
        SELECT * FROM scores WHERE
            (common>=2 AND common=longer AND longer<:neighbors)
            OR (common>=3 AND common*4>=longer*3 AND cosine IS NULL)
            OR (singles AND (shorter>=2 OR common>0)
                AND cosine>=:single_similarity
                AND contrast BETWEEN :single_contrast AND 1.0)
            OR (NOT singles AND cosine>=:threshold
                AND support>=least(2,evidence)
                AND contrast BETWEEN :contrast AND 1.0
                AND (evidence>=2 OR common>0))
    ), winner AS (
        SELECT m.topic FROM members m JOIN accepted n ON n.id=m.id
        JOIN accepted r ON r.id=m.root
        ORDER BY (n.common=n.longer AND n.common>=2) DESC,
            least(n.contrast,r.contrast) DESC NULLS LAST,
            n.common DESC,n.id LIMIT 1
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
        policy: AnalyticsPolicy,
    ) -> int:
        rows = await self.session.execute(
            text("""
            SELECT id,old_topic FROM intelligence.topic_queue
            WHERE build=:build ORDER BY id LIMIT :limit FOR UPDATE
        """),
            dict(
                build=build,
                limit=policy.batch,
            ),
        )
        batch = rows.all()

        for discussion, old in batch:
            params = dict(
                build=build,
                id=discussion,
                neighbors=policy.neighbors,
                old=old,
                threshold=policy.topic_similarity,
                contrast=policy.topic_contrast,
                single_similarity=policy.single_similarity,
                single_contrast=policy.single_contrast,
                background=policy.topic_background,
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
