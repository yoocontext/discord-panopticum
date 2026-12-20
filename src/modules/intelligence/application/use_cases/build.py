from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.api import ReadableSourcesCm, ReadableSourcesUc
from modules.intelligence.application.contracts.analytics import (
    AnalyticsPolicy,
    Publication,
)
from modules.intelligence.application.contracts.embedding import Profile
from modules.intelligence.application.interfaces.queries.analytics import (
    IAnalytics,
)
from seedwork.application.command import BaseCm
from seedwork.application.result import BaseRs
from seedwork.application.use_case import BaseUc


@dataclass(frozen=True, slots=True, kw_only=True)
class BuildCm(BaseCm):
    guild_id: int


@dataclass(frozen=True, slots=True, kw_only=True)
class BuildRs(BaseRs):
    processed: int


@dataclass(kw_only=True)
class BuildUc(BaseUc[BuildCm, BuildRs]):
    _access: ReadableSourcesUc
    _policy: AnalyticsPolicy
    _profile: Profile
    _queries: IAnalytics
    _session: AsyncSession

    async def act(
        self,
        *,
        command: BuildCm,
    ) -> BuildRs:
        candidates = frozenset(
            s for s in self._policy.sources if s.guild_id == command.guild_id
        )
        grants = await self._access.act(
            command=ReadableSourcesCm(sources=candidates)
        )

        if not grants.sources or not self._policy.days:
            return BuildRs(processed=0)

        publication = Publication(
            guild_id=command.guild_id,
            sources=grants.sources,
            profile=self._profile.text_key,
        )
        now = datetime.now(UTC)
        first = now.date() - timedelta(days=self._policy.days - 1)

        # publish queue rows before workers lock them for aggregation
        async with self._session.begin():
            build = await self._queries.register(publication=publication)
            await self._queries.schedule(
                build=build,
                first=first,
                last=now.date(),
            )

        async with self._session.begin():
            count = await self._queries.publish(
                build=build,
                at=now,
                limit=self._policy.batch,
            )

        return BuildRs(processed=count)
