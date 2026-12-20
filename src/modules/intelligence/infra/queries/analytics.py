from dataclasses import dataclass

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
