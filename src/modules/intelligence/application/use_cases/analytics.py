import secrets
from dataclasses import dataclass
from datetime import (
    UTC,
    datetime,
    timedelta,
)

from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.api import (
    ReadableSourcesCm,
    ReadableSourcesUc,
)
from modules.intelligence.application.contracts.analytics import (
    Activity,
    AnalyticsPolicy,
    CoverageDay,
    Overview,
    Publication,
    TopicRank,
)
from modules.intelligence.application.contracts.embedding import Profile
from modules.intelligence.application.contracts.excerpts import Quote
from modules.intelligence.application.interfaces.queries.analytics import (
    IAnalytics,
)
from modules.intelligence.application.interfaces.queries.excerpts import (
    IExcerpts,
)
from seedwork.application.command import BaseCm
from seedwork.application.result import BaseRs
from seedwork.application.use_case import BaseUc


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class AnalyticsCm(BaseCm):
    guild_id: int
    window: Overview | None = None
    topic: int | None = None
    seed: int | None = None
    limit: int = 10


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class AnalyticsRs(BaseRs):
    publication: Publication
    build: int | None
    days: list[CoverageDay]
    expected: int
    now: datetime
    embedding_channels: int
    enabled: bool
    activity: list[Activity]
    outside: bool
    ready: bool
    ranking: list[TopicRank]
    quotes: list[Quote]
    seed: int | None


@dataclass(kw_only=True)
class AnalyticsUc(BaseUc[AnalyticsCm, AnalyticsRs]):
    _excerpts: IExcerpts
    _access: ReadableSourcesUc
    _policy: AnalyticsPolicy
    _profile: Profile
    _queries: IAnalytics
    _session: AsyncSession

    async def act(
        self,
        *,
        command: AnalyticsCm,
    ) -> AnalyticsRs:
        candidates = frozenset(
            s for s in self._policy.sources if s.guild_id == command.guild_id
        )
        grants = await self._access.act(
            command=ReadableSourcesCm(sources=candidates)
        )

        if not grants.sources:
            raise PermissionError

        publication = Publication(
            guild_id=command.guild_id,
            sources=grants.sources,
            profile=self._profile.text_key,
            algorithm=self._policy.algorithm,
        )
        now = datetime.now(UTC)
        first = now.date() - timedelta(days=self._policy.days - 1)

        last = now.date()
        window = command.window
        outside = False
        activity: list[Activity] = []

        ranking: list[TopicRank] = []
        quotes: list[Quote] = []
        seed = command.seed

        if window:
            outside = window.first < first or window.last > last
            first = max(window.first, first)
            last = min(window.last, last)

        expected = max(0, (last - first).days + 1)

        async with self._session.begin():
            await self._queries.snapshot()
            build = await self._queries.find(publication=publication)
            ready = build is not None and await self._queries.ready(build=build)
            days = (
                await self._queries.coverage(
                    build=build,
                    first=first,
                    last=last,
                )
                if build is not None
                else []
            )

            if (
                window
                and not outside
                and build is not None
                and len(days) == expected
                and all(d.built == len(grants.sources) for d in days)
            ):
                activity = await self._queries.activity(
                    build=build,
                    window=window,
                )

                if ready:
                    ranking = await self._queries.ranking(
                        build=build,
                        window=window,
                        topic=command.topic,
                        limit=command.limit,
                    )

                    if command.topic is not None and len(ranking) > 1:
                        if seed is None:
                            seed = secrets.randbits(53)

                        quotes = await self._excerpts.sample(
                            build=build,
                            topic=command.topic,
                            window=window,
                            seed=seed,
                        )

        return AnalyticsRs(
            ready=ready,
            ranking=ranking,
            quotes=quotes,
            seed=seed,
            publication=publication,
            build=build,
            days=days,
            expected=expected,
            activity=activity,
            outside=outside,
            now=now,
            enabled=self._policy.enabled,
            embedding_channels=len(grants.sources & self._profile.sources)
            if self._profile.enabled
            else 0,
        )
