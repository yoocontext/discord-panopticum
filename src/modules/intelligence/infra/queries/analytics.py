from dataclasses import dataclass
from datetime import (
    date,
    datetime,
)

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from modules.intelligence.application.contracts.analytics import Publication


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
            INSERT INTO intelligence.analytics_day(build,channel_id,day)
            SELECT b.id,c,CAST(:first AS date)+n
            FROM intelligence.analytics_build b,unnest(b.channels) c,
                generate_series(0,CAST(:last AS date)-CAST(:first AS date)) n
            WHERE b.id=:build AND NOT EXISTS (
                SELECT FROM intelligence.analytics_day d
                WHERE (d.build,d.channel_id,d.day)=
                    (b.id,c,CAST(:first AS date)+n))
            ON CONFLICT DO NOTHING
        """),
            dict(
                build=build,
                first=first,
                last=last,
            ),
        )

    async def publish(
        self,
        *,
        build: int,
        at: datetime,
        limit: int,
    ) -> int:
        rows = await self.session.execute(
            text("""
            WITH batch AS (
                SELECT build,channel_id,day FROM intelligence.analytics_day
                WHERE build=:build AND built_at IS NULL
                ORDER BY day DESC,channel_id LIMIT :limit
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
            )
            UPDATE intelligence.analytics_day d SET built_at=:at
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
