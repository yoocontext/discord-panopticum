from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from modules.intelligence.application.contracts.analytics import Overview
from modules.intelligence.application.contracts.personal import (
    Centroids,
    Interest,
    InterestVolume,
    Observation,
    Overlap,
    Personal,
    Projection,
)
from modules.intelligence.infra.queries.similar_users import similarity_sql
from modules.intelligence.infra.queries.trend_origins import origins_sql

centroids = """
    WITH sums AS (
        SELECT month,author,sum(texts)::bigint texts,sum(indexed)::bigint
            indexed,
            sum(point) point
        FROM intelligence.author_month
        WHERE build=:build AND month BETWEEN :first AND :last
        GROUP BY GROUPING SETS ((month,author),(author))
    ), centers AS (
        SELECT month,count(*) FILTER (WHERE vector_norm(point)>0) authors,
            sum(point) raw,sum(l2_normalize(point)) balanced
        FROM sums GROUP BY month
    ), calendar AS (
        SELECT month FROM intelligence.personal_month
        WHERE build=:build AND month BETWEEN :first AND :last
        UNION ALL SELECT NULL::date
    ), series AS (
        SELECT m.month,c.raw,c.balanced,coalesce(c.authors,0) authors,
            coalesce(a.texts,0) texts,coalesce(a.indexed,0) indexed,a.point,
            lag(a.point) OVER (ORDER BY m.month NULLS FIRST) previous
        FROM calendar m LEFT JOIN centers c ON c.month IS NOT DISTINCT FROM
            m.month
        LEFT JOIN sums a ON a.month IS NOT DISTINCT FROM m.month AND
            a.author=:author
    )
    SELECT month,texts,indexed,authors,
        CASE WHEN vector_norm(point)>0 AND vector_norm(raw)>0
            THEN 1-(point <=> raw) END by_message,
        CASE WHEN vector_norm(point)>0 AND vector_norm(balanced)>0
            THEN 1-(point <=> balanced) END balanced,
        CASE WHEN month>:first AND vector_norm(point)>0 AND
            vector_norm(previous)>0
            THEN point <=> previous END distance
    FROM series ORDER BY month NULLS FIRST
"""

projection = """
    WITH counts AS (
        SELECT topic,sum(turns)::bigint server,
            coalesce(sum(turns) FILTER (WHERE author=:author),0)::bigint turns
        FROM intelligence.author_topic
        WHERE build=:build AND month BETWEEN :first AND :last GROUP BY topic
    ), shares AS (
        SELECT *,sum(server) OVER ()::bigint total FROM counts
    )
    SELECT s.*,r.title FROM shares s JOIN intelligence.topic_review r
        ON r.build=:build AND r.topic=s.topic
    WHERE s.turns>0 ORDER BY s.turns DESC,s.topic LIMIT :limit
"""

overlaps = """
    WITH common AS (
        SELECT interest,topic,sum(turns)::bigint turns
        FROM intelligence.author_topic
        WHERE build=:build AND author=:author AND month BETWEEN :first AND :last
            AND interest<>0 AND topic<>0
        GROUP BY interest,topic
    )
    SELECT DISTINCT ON (interest) interest AS identity,c.topic,c.turns,r.title
    FROM common c JOIN intelligence.topic_review r
        ON r.build=:build AND r.topic=c.topic
    ORDER BY interest,c.turns DESC,c.topic
"""

volumes = """
    WITH history AS (
        SELECT month,interest AS identity,turns,center,
            lag(center) OVER w previous,lag(month) OVER w prior
        FROM intelligence.interest_month
        WHERE build=:build AND author=:author AND month BETWEEN :first AND :last
        WINDOW w AS (PARTITION BY interest ORDER BY month)
    )
    SELECT month,identity,turns,CASE WHEN month=prior+interval '1 month'
        AND vector_norm(center)>0 AND vector_norm(previous)>0
        THEN center <=> previous END distance
    FROM history ORDER BY month,identity
"""

turns = """
    WITH points AS (
        SELECT m.author_id author,t.turn_id identity,coalesce(d.topic,0) topic,
            l2_normalize(sum(f.embedding)) point
        FROM intelligence.turn_line t
        JOIN intelligence.analytics_build b ON b.id=t.build
        JOIN intelligence.discussion d ON d.build=t.build AND d.id=t.discussion
        JOIN discord.message m ON m.message_id=t.message_id AND
            m.channel_id=t.channel_id
        LEFT JOIN intelligence.text_fact f ON f.channel_id=t.channel_id
            AND f.message_id=t.message_id AND f.profile=b.profile
        WHERE t.build=:build AND t.turn_id>=intelligence.day_id(:month)
            AND t.turn_id<intelligence.day_id((CAST(:month AS date)+interval
                '1 month')::date)
        GROUP BY m.author_id,t.turn_id,d.topic
    )
    SELECT author,identity,CASE WHEN vector_norm(point)>0 THEN point::real[]
        END point,
        false prior,topic FROM points
    UNION ALL
    SELECT author,interest,anchor::real[],true,0
    FROM intelligence.interest_month
    WHERE build=:build AND month<:month AND anchor IS NOT NULL
        AND author IN (SELECT author FROM points)
    ORDER BY author,prior DESC,identity
"""


@dataclass(kw_only=True)
class PersonalQueries:
    session: AsyncSession

    async def pending(
        self,
        *,
        build: int,
        version: str,
        limit: int,
    ) -> list[date]:
        rows = await self.session.scalars(
            text("""
            SELECT m.month FROM intelligence.analytics_month m
            LEFT JOIN intelligence.personal_month p USING(build,month)
            WHERE m.build=:build AND p.version IS DISTINCT FROM :version
            ORDER BY m.month LIMIT :limit
        """),
            dict(
                build=build,
                version=version,
                limit=limit,
            ),
        )

        return list(rows)

    async def observations(
        self,
        *,
        build: int,
        month: date,
    ) -> list[Observation]:
        rows = await self.session.execute(
            text(turns),
            dict(
                build=build,
                month=month,
            ),
        )

        return [Observation(**row) for row in rows.mappings()]

    async def publish(
        self,
        *,
        build: int,
        month: date,
        version: str,
        groups: list[Interest],
    ) -> None:
        params = dict(
            build=build,
            month=month,
            version=version,
        )

        await self.session.execute(
            text("""
            DELETE FROM intelligence.personal_month WHERE build=:build AND
                month>=:month
        """),
            params,
        )
        await self.session.execute(
            text("""
            INSERT INTO intelligence.personal_month VALUES (:build,:month,
                :version)
        """),
            params,
        )
        await self.session.execute(
            text("""
            INSERT INTO intelligence.author_month
            SELECT build,:month,author_id,sum(texts),sum(indexed),
                sum(vector_sum)
            FROM intelligence.activity
            WHERE build=:build AND day>=:month AND day<CAST(:month AS
                date)+interval '1 month'
            GROUP BY build,author_id
        """),
            params,
        )

        await self.session.execute(
            text("""
            INSERT INTO intelligence.participation
            SELECT t.build,:month,m.author_id,t.discussion,coalesce(d.topic,0),
                min(t.turn_id),count(DISTINCT t.turn_id),count(*),
                count(f.embedding),sum(f.embedding),sum(length(m.content)),
                count(*) FILTER (WHERE m.content LIKE '%?%'),
                count(*) FILTER (WHERE m.content LIKE '%!%'),
                count(*) FILTER (WHERE strpos(m.content,chr(10))>0)
            FROM intelligence.turn_line t
            JOIN intelligence.analytics_build b ON b.id=t.build
            JOIN intelligence.discussion d ON d.build=t.build AND
                d.id=t.discussion
            JOIN discord.message m ON m.message_id=t.message_id AND
                m.channel_id=t.channel_id
            LEFT JOIN intelligence.text_fact f ON f.channel_id=t.channel_id
                AND f.message_id=t.message_id AND f.profile=b.profile
            WHERE t.build=:build AND t.turn_id>=intelligence.day_id(:month)
                AND t.turn_id<intelligence.day_id((CAST(:month AS
                    date)+interval '1 month')::date)
            GROUP BY t.build,m.author_id,t.discussion,d.topic
            """),
            params,
        )

        if groups:
            await self.session.execute(
                text("""
                INSERT INTO intelligence.author_topic
                VALUES (:build,:month,:author,:interest,:topic,:turns)
            """),
                [
                    dict(
                        build=build,
                        month=month,
                        author=group.author,
                        interest=group.identity,
                        topic=topic,
                        turns=count,
                    )
                    for group in groups
                    for topic, count in group.topics.items()
                ],
            )
            await self.session.execute(
                text("""
                INSERT INTO intelligence.interest_month
                VALUES (:build,:month,:author,:identity,:turns,
                    CAST(:anchor AS real[])::vector,CAST(:center AS
                        real[])::vector)
            """),
                [
                    dict(
                        **params,
                        **asdict(group),
                    )
                    for group in groups
                ],
            )

    async def profile(
        self,
        *,
        build: int,
        window: Overview,
        author: int,
        minimum: int,
        version: str,
        limit: int,
    ) -> Personal:
        params = dict(
            build=build,
            author=author,
            first=window.first,
            last=window.last,
            limit=limit,
        )
        name = await self.session.scalar(
            text("""
            SELECT coalesce(nick,global_name,username) FROM discord.member
            JOIN intelligence.analytics_build USING(guild_id)
            WHERE id=:build AND user_id=:author AND EXISTS (
                SELECT FROM intelligence.author_month WHERE build=:build
                AND author=:author AND month BETWEEN :first AND :last
            )
        """),
            params,
        )
        centers = await self.session.execute(text(centroids), params)
        groups = await self.session.execute(text(volumes), params)
        topics = await self.session.execute(text(projection), params)

        common = await self.session.execute(text(overlaps), params)

        return Personal(
            overlaps={
                row["identity"]: Overlap(**row) for row in common.mappings()
            },
            name=name,
            minimum=minimum,
            version=version,
            centers=[Centroids(**row) for row in centers.mappings()],
            groups=[InterestVolume(**row) for row in groups.mappings()],
            projection=[Projection(**row) for row in topics.mappings()],
        )

    async def comparisons(
        self,
        *,
        build: int,
        window: Overview,
        author: int | None,
        topic: int | None,
        metric: str | None,
        gaps: list[date],
        minimum: int,
        limit: int,
    ) -> list[dict[str, Any]]:
        query = similarity_sql(metric=metric) if metric else origins_sql

        rows = await self.session.execute(
            text(query),
            dict(
                build=build,
                first=window.first,
                last=window.last,
                author=author,
                topic=topic,
                gaps=gaps,
                minimum=minimum,
                limit=limit,
            ),
        )

        return [dict(row) for row in rows.mappings()]
