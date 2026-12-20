from dataclasses import dataclass
from datetime import (
    date,
    datetime,
)

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from modules.intelligence.application.contracts.analytics import (
    Activity,
    CoverageDay,
    DirectionTopic,
    Overview,
    Publication,
    TopicRank,
    boundary,
)
from modules.intelligence.infra.queries.mappers import analytics as mapper
from modules.intelligence.infra.queries.ranking import (
    baseline_sql,
    directions_sql,
    ranking_sql,
)

partial_days = """
    UNION ALL
    SELECT d.day,f.author_id,count(*),count(*) FILTER (WHERE f.has_text),
        count(f.embedding) FILTER (WHERE f.profile=v.profile),
        count(f.failure) FILTER (WHERE f.profile=v.profile)
    FROM intelligence.analytics_day d
    JOIN intelligence.analytics_build v ON v.id=d.build
    CROSS JOIN LATERAL (
        SELECT * FROM intelligence.text_fact
        WHERE channel_id=d.channel_id
            AND message_id>=greatest(intelligence.day_id(d.day),:lo)
            AND message_id<least(intelligence.day_id(d.day+1),:hi)
        OFFSET 0
    ) f
    WHERE d.build=:build AND d.day=ANY(CAST(:edges AS date[]))
    GROUP BY d.day,f.author_id
"""


@dataclass(kw_only=True)
class Analytics:
    session: AsyncSession

    async def find(
        self,
        *,
        publication: Publication,
    ) -> int | None:
        result = await self.session.scalar(
            text("""
            SELECT id FROM intelligence.analytics_build
            WHERE guild_id=:guild AND channels=CAST(:channels AS bigint[])
                AND profile=:profile AND algorithm=:algorithm
        """),
            dict(
                guild=publication.guild_id,
                channels=publication.channels,
                profile=publication.profile,
                algorithm=publication.algorithm,
            ),
        )

        return int(result) if result is not None else None

    async def register(
        self,
        *,
        publication: Publication,
    ) -> int:
        await self.session.execute(
            text("""
            INSERT INTO intelligence.analytics_build
                (guild_id,channels,profile,algorithm)
            VALUES (:guild,:channels,:profile,:algorithm)
            ON CONFLICT DO NOTHING
        """),
            dict(
                guild=publication.guild_id,
                channels=publication.channels,
                profile=publication.profile,
                algorithm=publication.algorithm,
            ),
        )
        build = await self.find(publication=publication)
        assert build is not None

        return build

    async def schedule(
        self,
        *,
        build: int,
        first: date,
        last: date,
    ) -> None:
        changed = await self.session.scalar(
            text("""
            UPDATE intelligence.analytics_build
            SET scheduled_from=:first,scheduled_to=:last WHERE id=:build
            AND (scheduled_from,scheduled_to) IS DISTINCT FROM
                (CAST(:first AS date),CAST(:last AS date))
            RETURNING id
            """),
            dict(
                build=build,
                first=first,
                last=last,
            ),
        )

        if changed is None:
            return

        await self.session.execute(
            text("""
            DELETE FROM intelligence.analytics_day
            WHERE build=:build AND day<:first
        """),
            dict(
                build=build,
                first=first,
            ),
        )

        await self.session.execute(
            text("""
                DELETE FROM intelligence.analytics_month WHERE build=:build
                    AND month<date_trunc(
                        'month',CAST(:first AS date)::timestamp)
            """),
            dict(build=build, first=first),
        )

        # a retained discussion may have started before the new window
        await self.session.execute(
            text("""
            UPDATE intelligence.analytics_day d SET pending=true
            WHERE build=:build AND day=:first AND EXISTS (
                SELECT FROM intelligence.turn_line t
                WHERE t.build=d.build AND t.channel_id=d.channel_id
                AND t.day=d.day AND t.discussion<intelligence.day_id(:first))
        """),
            dict(
                build=build,
                first=first,
            ),
        )

        inserted = await self.session.scalar(
            text("""
            WITH added AS (
            INSERT INTO intelligence.analytics_day(build,channel_id,day)
            SELECT b.id,c,CAST(:first AS date)+n
            FROM intelligence.analytics_build b,unnest(b.channels) c,
                generate_series(0,CAST(:last AS date)-CAST(:first AS date)) n
            WHERE b.id=:build AND NOT EXISTS (
                SELECT FROM intelligence.analytics_day d
                WHERE (d.build,d.channel_id,d.day)=
                    (b.id,c,CAST(:first AS date)+n))
            ON CONFLICT DO NOTHING RETURNING 1
            ) SELECT EXISTS (SELECT FROM added)
        """),
            dict(
                build=build,
                first=first,
                last=last,
            ),
        )

        if inserted:
            await self.session.execute(
                text("SELECT pg_advisory_xact_lock(720631,1)")
            )

    async def publish(
        self,
        *,
        build: int,
        at: datetime,
        limit: int,
    ) -> int:
        # a concurrent invalidation must abort a stale source snapshot
        await self.session.execute(
            text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        )

        rows = await self.session.execute(
            text("""
            WITH batch AS (
                SELECT build,channel_id,day FROM intelligence.analytics_day
                WHERE build=:build AND built_at IS NULL
                ORDER BY day,channel_id LIMIT :limit
                FOR UPDATE SKIP LOCKED
            ), saved AS (
                INSERT INTO intelligence.activity
                SELECT b.build,b.channel_id,b.day,f.author_id,
                    count(*), count(*) FILTER (WHERE f.has_text),
                    count(f.embedding) FILTER (WHERE f.profile=v.profile),
                    count(f.failure) FILTER (WHERE f.profile=v.profile),
                    sum(f.embedding) FILTER (WHERE f.profile=v.profile)
                FROM batch b
                JOIN intelligence.analytics_build v ON v.id=b.build
                CROSS JOIN LATERAL (
                    SELECT * FROM intelligence.text_fact
                    WHERE channel_id=b.channel_id
                      AND message_id>=intelligence.day_id(b.day)
                      AND message_id<intelligence.day_id(b.day+1)
                    OFFSET 0
                ) f
                GROUP BY b.build,b.channel_id,b.day,f.author_id
                RETURNING channel_id,day
            )
            UPDATE intelligence.analytics_day d SET built_at=:at,
                pending=d.pending OR (b.channel_id,b.day) IN (SELECT * FROM
                    saved)
            FROM batch b WHERE (d.build,d.channel_id,d.day)=
                (b.build,b.channel_id,b.day) RETURNING d.day
        """),
            dict(
                build=build,
                at=at,
                limit=limit,
            ),
        )

        return len(rows.all())

    async def coverage(
        self,
        *,
        build: int,
        first: date,
        last: date,
    ) -> list[CoverageDay]:
        rows = await self.session.execute(
            text("""
            SELECT d.day,
                count(DISTINCT d.channel_id)
                    FILTER (WHERE d.built_at IS NOT NULL) AS built,
                bool_and(d.synced) synced,bool_or(d.gap) gap,
                max(d.built_at) latest,coalesce(sum(a.texts),0) texts,
                coalesce(sum(a.indexed),0) indexed,
                coalesce(sum(a.failed),0) failed
            FROM intelligence.day_coverage d
            LEFT JOIN intelligence.activity a USING(build,channel_id,day)
            WHERE d.build=:build AND d.day BETWEEN :first AND :last
            GROUP BY d.day ORDER BY d.day
        """),
            dict(
                build=build,
                first=first,
                last=last,
            ),
        )

        return [mapper.coverage(row=row) for row in rows.mappings()]

    async def snapshot_for_write(self) -> None:
        await self.session.execute(
            text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        )

    async def snapshot(self) -> None:
        await self.session.execute(
            text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        )

    async def activity(
        self,
        *,
        build: int,
        window: Overview,
    ) -> list[Activity]:
        edges = window.edges
        partial = partial_days if edges else ""
        rows = await self.session.execute(
            text(f"""
            WITH calendar AS (
                SELECT CAST(:first AS date)+n AS day
                FROM generate_series(
                    0,CAST(:last AS date)-CAST(:first AS date)
                ) n
            ), facts AS (
                SELECT day,author_id,messages,texts,indexed,failed
                FROM intelligence.activity
                WHERE build=:build AND day BETWEEN :first AND :last
                    AND day<>ALL(CAST(:edges AS date[]))
                {partial}
            ), series AS (
                SELECT date_trunc(:unit,c.day::timestamp)::date AS bucket,
                    c.day,f.author_id,f.messages,f.texts,f.indexed,f.failed
                FROM calendar c LEFT JOIN facts f USING(day)
            )
            SELECT bucket,coalesce(sum(messages),0) AS messages,
                count(DISTINCT author_id) AS authors,
                count(DISTINCT day) FILTER (WHERE messages>0) AS active_days,
                coalesce(sum(texts),0) AS texts,
                coalesce(sum(indexed),0) AS indexed,
                coalesce(sum(failed),0) AS failed
            FROM series GROUP BY GROUPING SETS ((),(bucket))
            ORDER BY bucket NULLS FIRST
        """),
            dict(
                build=build,
                first=window.first,
                last=window.last,
                unit=window.bucket,
                edges=edges,
                lo=boundary(at=window.period.start),
                hi=boundary(at=window.period.end),
            ),
        )

        return [mapper.activity(row=row) for row in rows.mappings()]

    async def ready(
        self,
        *,
        build: int,
        version: str,
    ) -> bool:
        return await self.catalogue_ready(
            build=build
        ) and not await self.session.scalar(
            text("""
                SELECT EXISTS(SELECT FROM intelligence.analytics_month
                    WHERE build=:build AND published_at IS NULL)
                    OR EXISTS(SELECT FROM intelligence.analytics_build
                        WHERE id=:build AND direction_version IS DISTINCT
                            FROM :version)
            """),
            dict(
                build=build,
                version=version,
            ),
        )

    async def catalogue_ready(
        self,
        *,
        build: int,
    ) -> bool:
        return bool(
            await self.session.scalar(
                text("""
            SELECT NOT EXISTS (SELECT FROM intelligence.analytics_day
                WHERE build=:build AND (built_at IS NULL OR pending))
            AND NOT EXISTS (SELECT FROM intelligence.topic_queue WHERE
                build=:build)
        """),
                dict(build=build),
            )
        )

    async def ranking(
        self,
        *,
        build: int,
        window: Overview,
        topic: int | None,
        limit: int,
    ) -> list[TopicRank]:
        rows = await self.session.execute(
            text(ranking_sql),
            dict(
                build=build,
                topic=topic,
                limit=limit,
                first=window.first,
                last=window.last,
                unit=window.bucket,
                edges=window.edges,
                lo=boundary(at=window.period.start),
                hi=boundary(at=window.period.end),
            ),
        )

        return [mapper.rank(row=row) for row in rows.mappings()]

    async def volume(
        self, *, build: int, window: Overview, topics: list[int]
    ) -> dict[int, int]:
        rows = await self.session.execute(
            text(baseline_sql),
            dict(
                build=build,
                first=window.first,
                last=window.last,
                topics=topics,
                edges=window.edges,
                lo=boundary(at=window.period.start),
                hi=boundary(at=window.period.end),
            ),
        )

        # zero is reserved for the remainder including noise
        return {topic or 0: count for topic, count in rows}

    async def directions(
        self,
        *,
        build: int,
        window: Overview,
        limit: int,
        direction: int | None = None,
    ) -> list[DirectionTopic]:
        rows = await self.session.execute(
            text(directions_sql),
            dict(
                direction=direction,
                build=build,
                limit=limit,
                first=window.first,
                last=window.last,
                unit=window.bucket,
                edges=window.edges,
                lo=boundary(at=window.period.start),
                hi=boundary(at=window.period.end),
            ),
        )

        return [
            DirectionTopic(
                direction=row.direction,
                group_title=row.group_title,
                group_status=row.group_status,
                revision=row.revision,
                topic=row.topic,
                title=row.title,
                status=row.status,
                turns=int(row.turns or 0),
                volume=row.volume or {},
            )
            for row in rows
        ]
