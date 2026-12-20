import secrets
from dataclasses import dataclass
from datetime import (
    UTC,
    datetime,
    timedelta,
)
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.api import (
    Period,
    ReadableSourcesCm,
    ReadableSourcesUc,
)
from modules.intelligence.application.contracts.analytics import (
    Activity,
    AnalyticsPolicy,
    CoverageDay,
    DirectionTopic,
    Overview,
    Publication,
    TopicRank,
)
from modules.intelligence.application.contracts.embedding import Profile
from modules.intelligence.application.contracts.evolution import (
    Baseline,
    TopicMonth,
)
from modules.intelligence.application.contracts.excerpts import Quote
from modules.intelligence.application.contracts.personal import Personal
from modules.intelligence.application.contracts.review import (
    Card,
    Cursor,
    Review,
    StaleCursorError,
)
from modules.intelligence.application.interfaces.queries.analytics import (
    IAnalytics,
)
from modules.intelligence.application.interfaces.queries.excerpts import (
    IExcerpts,
)
from modules.intelligence.application.interfaces.queries.months import IMonths
from modules.intelligence.application.interfaces.queries.personal import (
    IPersonal,
)
from modules.intelligence.application.interfaces.queries.review import IReview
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
    review: Review | None = None
    direction: bool = False
    evolution: bool = False
    compare: bool = False
    author: int | None = None
    metric: str | None = None
    origins: bool = False

    @property
    def synthetic(self) -> bool:
        return (
            self.author is not None or self.origins or self.metric is not None
        )


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class AnalyticsRs(BaseRs):
    comparisons: list[dict[str, Any]] | None
    minimum: int
    personal_version: str
    personal: Personal | None
    baseline: Baseline | None
    months: list[TopicMonth]
    cards: list[Card]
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
    directions: list[DirectionTopic]
    quotes: list[Quote]
    seed: int | None


@dataclass(kw_only=True)
class AnalyticsUc(BaseUc[AnalyticsCm, AnalyticsRs]):
    _months: IMonths
    _personal: IPersonal
    _review: IReview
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
        publication = await self._publication(command=command)
        now = datetime.now(UTC)
        first = now.date() - timedelta(days=self._policy.days - 1)

        last = now.date()
        window = command.window
        outside = False
        activity: list[Activity] = []

        ranking: list[TopicRank] = []
        directions: list[DirectionTopic] = []
        quotes: list[Quote] = []
        cards: list[Card] = []
        baseline = None
        months: list[TopicMonth] = []
        seed = command.seed
        personal = None
        comparisons = None

        if window:
            outside = window.first < first or window.last > last
            first = max(window.first, first)
            last = min(window.last, last)

        expected = max(0, (last - first).days + 1)

        async with self._session.begin():
            await self._queries.snapshot()
            build = await self._queries.find(publication=publication)
            ready = build is not None and await self._queries.ready(
                build=build,
                version=self._policy.direction_version,
            )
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
                and all(d.built == len(publication.sources) for d in days)
            ):
                if command.synthetic and ready:
                    personal, comparisons = await self._synthetic_reports(
                        command=command,
                        build=build,
                        window=window,
                        days=days,
                        now=now,
                    )

                if command.review and ready:
                    cards = await self._cards(
                        build=build,
                        window=window,
                        review=command.review,
                        direction=command.direction,
                        topic=command.topic,
                        limit=command.limit,
                    )

                if (
                    not command.synthetic
                    and not command.review
                    and not command.evolution
                ):
                    activity = await self._queries.activity(
                        build=build,
                        window=window,
                    )

                if (
                    not command.synthetic
                    and ready
                    and not command.review
                    and not command.evolution
                ):
                    ranking = await self._queries.ranking(
                        build=build,
                        window=window,
                        topic=None if command.direction else command.topic,
                        limit=0 if command.direction else command.limit,
                    )

                    if command.topic is None or command.direction:
                        directions = await self._queries.directions(
                            direction=command.topic,
                            build=build,
                            window=window,
                            limit=command.limit,
                        )

                    baseline = await self._baseline(
                        command=command,
                        window=window,
                        build=build,
                        ranking=ranking,
                        days=days,
                        now=now,
                    )
                    seed, quotes = await self._examples(
                        command=command,
                        build=build,
                        window=window,
                        ranking=ranking,
                        directions=directions,
                    )

                if (
                    not command.synthetic
                    and ready
                    and window.bucket == "month"
                    and not command.review
                ):
                    months = await self._history(
                        command=command,
                        build=build,
                        window=window,
                        ranking=ranking,
                    )

        if command.review and command.review.sample_cursor and not cards:
            raise StaleCursorError

        return AnalyticsRs(
            comparisons=comparisons,
            minimum=self._policy.min_author_turns,
            personal_version=self._policy.personal_version,
            personal=personal,
            directions=directions,
            months=months,
            baseline=baseline,
            cards=cards,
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
            embedding_channels=len(publication.sources & self._profile.sources)
            if self._profile.enabled
            else 0,
        )

    async def _cards(
        self,
        *,
        build: int,
        window: Overview,
        review: Review,
        direction: bool,
        topic: int | None,
        limit: int,
    ) -> list[Card]:
        queue = Cursor(
            build=build,
            window=window,
            scope=f"{direction}:queue:{review.status}",
        )
        after = queue.decode(value=review.cursor) if review.cursor else None
        candidates = await self._review.queue(
            build=build,
            window=window,
            status=review.status,
            topic=topic,
            after=after,
            direction=direction,
            limit=limit + 1,
        )
        cards: list[Card] = []

        for index, candidate in enumerate(candidates[:limit]):
            sample = Cursor(
                build=build,
                window=window,
                scope=f"{direction}:sample:{candidate.topic}:{candidate.revision}",
            )
            seed, skipped = (
                sample.decode(value=review.sample_cursor)
                if review.sample_cursor
                else (secrets.randbits(53), 0)
            )
            quotes, total = await self._excerpts.page(
                build=build,
                window=window,
                topic=candidate.topic,
                seed=seed,
                skipped=skipped,
                direction=direction,
            )
            turns = len({q.turn for q in quotes})
            continuations = [
                sample.encode(
                    first=seed,
                    second=n,
                )
                if n < total
                else None
                for n in range(skipped + 1, skipped + turns + 1)
            ]
            following = (
                queue.encode(
                    first=candidate.authors,
                    second=candidate.topic,
                )
                if index + 1 < len(candidates)
                else None
            )

            cards.append(
                Card(
                    candidate=candidate,
                    quotes=quotes,
                    next_cursor=following,
                    continuations=continuations,
                )
            )

        return cards

    async def _history(
        self,
        *,
        build: int,
        window: Overview,
        command: AnalyticsCm,
        ranking: list[TopicRank],
    ) -> list[TopicMonth]:
        topic = command.topic

        if command.direction:
            if not command.evolution or not topic:
                return []

            return await self._months.direction_history(
                build=build,
                direction=topic,
                first=window.first.replace(day=1),
                last=window.last,
            )

        topics = (
            [topic]
            if topic
            else [r.topic for r in ranking if r.topic is not None]
        )

        if not topics:
            return []

        return await self._months.history(
            build=build,
            first=window.first.replace(day=1),
            last=window.last,
            topics=topics,
        )

    async def _examples(
        self,
        *,
        command: AnalyticsCm,
        build: int,
        window: Overview,
        ranking: list[TopicRank],
        directions: list[DirectionTopic],
    ) -> tuple[int | None, list[Quote]]:
        available = bool(directions) if command.direction else len(ranking) >= 2

        if command.topic is None or not available:
            return command.seed, []

        seed = (
            command.seed if command.seed is not None else secrets.randbits(53)
        )
        quotes = await self._excerpts.sample(
            direction=command.direction,
            build=build,
            topic=command.topic,
            window=window,
            seed=seed,
        )

        return seed, quotes

    async def _baseline(
        self,
        *,
        command: AnalyticsCm,
        window: Overview,
        build: int,
        ranking: list[TopicRank],
        days: list[CoverageDay],
        now: datetime,
    ) -> Baseline | None:
        if not command.compare:
            return None

        end = window.period.start
        period = Period(start=end - (window.period.end - end), end=end)
        prior = Overview(period=period, bucket=window.bucket)
        first = now.date() - timedelta(days=self._policy.days - 1)

        if prior.first < first:
            return Baseline(
                period=period, complete=False, turns=None, volume={}
            )

        history = await self._queries.coverage(
            build=build,
            first=prior.first,
            last=prior.last,
        )
        volume = await self._queries.volume(
            build=build,
            window=prior,
            topics=[r.topic for r in ranking if r.topic is not None],
        )
        complete = (
            window.period.end <= now
            and len(history) == (prior.last - prior.first).days + 1
            and all(d.synced and not d.gap for d in history + days)
        )

        return Baseline(
            period=period,
            complete=complete,
            turns=sum(volume.values()),
            volume=volume,
        )

    async def _publication(
        self,
        *,
        command: AnalyticsCm,
    ) -> Publication:
        if (
            command.synthetic
            and command.guild_id not in self._policy.synthetic_guilds
        ):
            raise PermissionError

        candidates = frozenset(
            s for s in self._policy.sources if s.guild_id == command.guild_id
        )
        grants = await self._access.act(
            command=ReadableSourcesCm(sources=candidates)
        )

        if not grants.sources:
            raise PermissionError

        return Publication(
            guild_id=command.guild_id,
            sources=grants.sources,
            profile=self._profile.text_key,
            algorithm=self._policy.algorithm,
        )

    async def _synthetic_reports(
        self,
        *,
        command: AnalyticsCm,
        build: int,
        window: Overview,
        days: list[CoverageDay],
        now: datetime,
    ) -> tuple[Personal | None, list[dict[str, Any]] | None]:
        version = self._policy.personal_version

        if await self._personal.pending(
            build=build,
            version=version,
            limit=1,
        ):
            return None, None

        if command.origins or command.metric:
            gaps = {
                day.day.replace(day=1)
                for day in days
                if day.gap or not day.synced or day.day >= now.date()
            }

            rows = await self._personal.comparisons(
                build=build,
                window=window,
                author=command.author,
                metric=command.metric,
                topic=command.topic,
                gaps=sorted(gaps),
                minimum=self._policy.min_author_turns,
                limit=command.limit,
            )

            return None, rows

        assert command.author is not None

        profile = await self._personal.profile(
            build=build,
            window=window,
            author=command.author,
            minimum=self._policy.min_author_turns,
            version=version,
            limit=command.limit,
        )

        return profile, None
