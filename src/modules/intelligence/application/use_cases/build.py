from asyncio import to_thread
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.api import ReadableSourcesCm, ReadableSourcesUc
from modules.intelligence.application.contracts.analytics import (
    AnalyticsPolicy,
    Publication,
    day_start,
)
from modules.intelligence.application.contracts.embedding import Profile
from modules.intelligence.application.interfaces.queries.analytics import (
    IAnalytics,
)
from modules.intelligence.application.interfaces.queries.months import IMonths
from modules.intelligence.application.interfaces.queries.personal import (
    IPersonal,
)
from modules.intelligence.application.interfaces.queries.topics import ITopics
from modules.intelligence.application.interfaces.queries.turns import ITurns
from modules.intelligence.application.services.constellation import (
    constellation,
)
from modules.intelligence.application.services.directions import directions
from modules.intelligence.application.services.discussions import discuss
from modules.intelligence.application.services.turns import join_lines
from seedwork.application.command import BaseCm
from seedwork.application.result import BaseRs
from seedwork.application.use_case import BaseUc


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class BuildCm(BaseCm):
    guild_id: int


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class BuildRs(BaseRs):
    processed: int
    rebuilt: int = 0


@dataclass(kw_only=True)
class BuildUc(BaseUc[BuildCm, BuildRs]):
    _access: ReadableSourcesUc
    _policy: AnalyticsPolicy
    _profile: Profile
    _topics: ITopics
    _months: IMonths
    _personal: IPersonal
    _turns: ITurns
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
            algorithm=self._policy.algorithm,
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

        rebuilt = await self._rebuild_discussions(build=build)

        async with self._session.begin():
            await self._queries.snapshot_for_write()
            matched = await self._topics.match(
                build=build,
                policy=self._policy,
            )

        published = await self._publish_months(build=build, at=now)

        if command.guild_id in self._policy.synthetic_guilds:
            published += await self._publish_personal(build=build)

        return BuildRs(
            processed=count,
            rebuilt=rebuilt + matched + published,
        )

    async def _rebuild_discussions(
        self,
        *,
        build: int,
    ) -> int:
        rebuilt = 0

        for _ in range(self._policy.batch):
            async with self._session.begin():
                await self._queries.snapshot_for_write()
                item = await self._turns.next_day(build=build)

                if not item:
                    break

                channel, day = item
                lines = await self._turns.lines(
                    build=build,
                    channel=channel,
                    day=day,
                )
                join_lines(
                    lines=lines,
                    pause_ms=self._policy.turn_ms,
                )
                discuss(
                    lines=lines,
                    policy=self._policy,
                )
                start = day_start(day=day)

                await self._turns.save(
                    build=build,
                    channel=channel,
                    day=day,
                    lines=[line for line in lines if line.id >= start],
                )
                rebuilt += 1

        return rebuilt

    async def _publish_months(self, *, build: int, at: datetime) -> int:
        async with self._session.begin():
            await self._queries.snapshot_for_write()

            if not await self._queries.catalogue_ready(build=build):
                return 0

            pending = await self._months.pending(
                build=build, limit=self._policy.batch + 1
            )
            months = pending[: self._policy.batch]

            for month in months:
                await self._months.publish(build=build, month=month, at=at)

            if months and len(months) == len(pending):
                await self._months.connect(
                    build=build,
                    neighbors=self._policy.neighbors,
                    threshold=self._policy.topic_similarity,
                )

            if len(months) == len(pending) and (
                months
                or not await self._queries.ready(
                    build=build,
                    version=self._policy.direction_version,
                )
            ):
                await self._publish_directions(build=build)

            return len(months)

    async def _publish_directions(
        self,
        *,
        build: int,
    ) -> None:
        evidence = await self._months.evidence(
            build=build,
            words=min(self._policy.direction_words, self._policy.neighbors),
        )

        membership = await to_thread(
            directions,
            evidence=evidence,
            similarity=self._policy.direction_similarity,
            support=self._policy.direction_support,
            neighbors=self._policy.neighbors,
        )

        await self._months.replace_directions(
            build=build,
            version=self._policy.direction_version,
            membership=membership,
        )

    async def _publish_personal(
        self,
        *,
        build: int,
    ) -> int:
        async with self._session.begin():
            await self._queries.snapshot_for_write()

            if not await self._queries.ready(
                build=build,
                version=self._policy.direction_version,
            ):
                return 0

            version = self._policy.personal_version
            months = await self._personal.pending(
                build=build,
                version=version,
                limit=self._policy.batch,
            )

            for month in months:
                observations = await self._personal.observations(
                    build=build,
                    month=month,
                )
                groups = await to_thread(
                    constellation,
                    observations=observations,
                    similarity=self._policy.interest_similarity,
                )
                await self._personal.publish(
                    build=build,
                    month=month,
                    version=version,
                    groups=groups,
                )

            return len(months)
