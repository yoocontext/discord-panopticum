from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from modules.discord.application.api import (
    DiagnosticsCm,
    DiagnosticsUc,
    ReadableSourcesCm,
    ReadableSourcesUc,
    StatisticsCm,
    StatisticsUc,
)
from modules.intelligence.application.api import (
    AnalyticsCm,
    AnalyticsUc,
    ContextCm,
    ContextUc,
    LabelCm,
    LabelUc,
    Material,
    Overview,
    Review,
    SearchCm,
    SearchUc,
    SelectionUc,
    Source,
)
from modules.mcp.application.contracts.items import (
    AnalyticsStatus,
    Cluster,
    Compare,
    Context,
    DirectionDetails,
    DirectionEvolution,
    Item,
    LabelDirection,
    LabelTopic,
    Page,
    Periods,
    Read,
    ReviewDirections,
    ReviewTopics,
    Search,
    Select,
    ServerOverview,
    Similar,
    SimilarUsers,
    Stats,
    SyncStatus,
    TopicDetails,
    TopicEvolution,
    TrendOrigins,
    UserConstellation,
    UserEvolution,
)
from modules.mcp.application.use_cases.mappers import (
    analytics,
    output,
    personal,
    selection,
)
from modules.mcp.application.use_cases.mappers.output import Data
from seedwork.application.command import BaseCm
from seedwork.application.result import BaseRs
from seedwork.application.use_case import BaseUc


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class ClientScope:
    sources: frozenset[Source]


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class QueryCm(BaseCm):
    name: str
    item: Item
    limit: int


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class QueryRs(BaseRs):
    data: Data


@dataclass(kw_only=True)
class QueryUc(BaseUc[QueryCm, QueryRs]):
    _label: LabelUc
    _analytics: AnalyticsUc
    _search: SearchUc
    _context: ContextUc
    _selection: SelectionUc
    _stats: StatisticsUc
    _diagnostics: DiagnosticsUc
    _client: ClientScope
    _access: ReadableSourcesUc

    @asynccontextmanager
    async def batch(self) -> AsyncGenerator[Data]:
        async with self._access.batch(sources=self._client.sources) as sources:
            info = await self._diagnostics.act(
                command=DiagnosticsCm(sources=sources)
            )
            covered = frozenset(e.source for e in info.directory if e.complete)

            yield dict(
                readable_channels=len(sources),
                history_incomplete=not sources
                or covered != sources
                or bool(info.gaps),
                channels_with_gaps=len({g.source for g in info.gaps}),
            )

    async def act(
        self,
        *,
        command: QueryCm,
    ) -> QueryRs:
        item = command.item

        if isinstance(item, (LabelTopic, LabelDirection)):
            identity = (
                item.direction_id
                if isinstance(item, LabelDirection)
                else item.topic_id
            )
            direction = isinstance(item, LabelDirection)
            decision = await self._label.act(
                command=LabelCm(
                    guild_id=int(item.guild_id),
                    topic=int(identity),
                    direction=direction,
                    expected=item.expected_revision,
                    action=item.action,
                    title=item.title,
                )
            )

            if decision.revision is None:
                return QueryRs(data=dict(error="stale_revision"))

            return QueryRs(
                data=dict(
                    **(
                        {"direction_id": identity}
                        if direction
                        else {"topic_id": identity}
                    ),
                    revision=decision.revision,
                    status=decision.status,
                )
            )

        access = ReadableSourcesCm(sources=self._client.sources)
        sources = (await self._access.act(command=access)).sources

        if not sources:
            raise PermissionError

        data = await self._query(
            command=command,
            sources=sources,
        )

        if not sources <= (await self._access.act(command=access)).sources:
            raise PermissionError

        return QueryRs(data=data)

    async def _query(
        self,
        *,
        command: QueryCm,
        sources: frozenset[Source],
    ) -> Data:
        item = command.item
        limit = command.limit

        if isinstance(item, AnalyticsStatus):
            return await self._analytics_report(item=item)

        if isinstance(item, Search):
            return await self._find(
                item=item,
                sources=sources,
                limit=limit,
            )

        if isinstance(item, Context):
            return await self._lines(
                item=item,
                sources=sources,
                limit=limit,
            )

        if isinstance(item, Stats):
            return await self._report(
                item=item,
                sources=sources,
                timeline=command.name == "get_activity_timeline",
                limit=limit,
            )

        if isinstance(item, (Select, Read, Similar, Compare, Cluster)):
            cm = selection.command(
                item=item,
                sources=sources,
                limit=limit,
            )
            result = await self._selection.act(command=cm)

            return output.selected(
                command=cm,
                result=result,
            )

        if isinstance(item, Page):
            listing = await self._diagnostics.act(
                command=DiagnosticsCm(sources=sources)
            )

            if isinstance(item, SyncStatus):
                return output.sync_status(
                    item=item,
                    result=listing,
                    limit=limit,
                )

            return output.directory(
                item=item,
                result=listing,
                limit=limit,
            )

        raise ValueError

    async def _find(
        self,
        *,
        item: Search,
        sources: frozenset[Source],
        limit: int,
    ) -> Data:
        end = item.offset + min(item.limit, limit)

        if item.offset >= 100:
            raise ValueError

        end = min(end, 100)

        result = await self._search.act(
            command=SearchCm(
                sources=sources,
                query=item.query,
                mode=item.mode,
                filters=item.scope.filters(),
                limit=min(100, end + 1),
                materials=frozenset(
                    Material[m.upper()] for m in item.materials
                ),
            )
        )

        return dict(
            messages=[
                output.hit(match=m) for m in result.matches[item.offset : end]
            ],
            next_offset=end if len(result.matches) > end else None,
            ranking_capped=len(result.matches) == end == 100,
            missing=result.missing,
            unsupported=result.unsupported,
        )

    async def _lines(
        self,
        *,
        item: Context,
        sources: frozenset[Source],
        limit: int,
    ) -> Data:
        source = Source(
            guild_id=int(item.guild_id),
            channel_id=int(item.channel_id),
        )

        if source not in sources:
            raise PermissionError

        result = await self._context.act(
            command=ContextCm(
                source=source,
                message_id=int(item.message_id),
                period=item.period.period() if item.period else None,
            )
        )

        if not result.lines:
            raise PermissionError

        lines = sorted(
            result.lines,
            key=lambda line: (
                line.record.message.message_id != int(item.message_id)
            ),
        )

        return dict(
            messages=[
                dict(
                    output.record(row=line.record),
                    reasons=sorted(line.reasons),
                )
                for line in lines[:limit]
            ],
            missing_parent=result.missing_parent,
            incomplete=result.incomplete,
            truncated=len(lines) > limit,
        )

    async def _report(
        self,
        *,
        item: Stats,
        sources: frozenset[Source],
        timeline: bool,
        limit: int,
    ) -> Data:
        ids = frozenset(
            s.channel_id
            for s in sources
            if s.guild_id == int(item.guild_id)
            and (not item.channel_ids or str(s.channel_id) in item.channel_ids)
        )

        if not ids:
            raise PermissionError

        result = await self._stats.act(
            command=StatisticsCm(
                guild_id=int(item.guild_id),
                channels=ids,
                period=item.period.period(),
            )
        )
        data = output.statistics(result=result)

        if timeline:
            data.update(
                activity=[
                    dict(
                        day=str(a.day),
                        channel_id=str(a.channel_id),
                        messages=a.messages,
                        files=a.files,
                    )
                    for a in result.activity[:limit]
                ],
                truncated=len(result.activity) > limit,
            )

        if isinstance(item, Periods):
            previous = await self._stats.act(
                command=StatisticsCm(
                    guild_id=int(item.guild_id),
                    channels=ids,
                    period=item.previous.period(),
                )
            )
            delta = result.messages - previous.messages
            data.update(
                previous=output.statistics(result=previous),
                delta=delta,
                relative=delta / previous.messages
                if previous.messages
                else None,
            )

        return data

    async def _review(
        self,
        *,
        item: ReviewTopics | ReviewDirections,
    ) -> Data:
        identity = (
            item.direction_id
            if isinstance(item, ReviewDirections)
            else item.topic_id
        )

        if (identity and item.cursor) or (item.sample_cursor and not identity):
            raise ValueError

        report = await self._analytics.act(
            command=AnalyticsCm(
                guild_id=int(item.guild_id),
                window=Overview(
                    period=item.period.period(),
                    bucket="month",
                ),
                topic=int(identity) if identity else None,
                direction=isinstance(item, ReviewDirections),
                limit=item.limit,
                review=Review(
                    status=item.status,
                    cursor=item.cursor,
                    sample_cursor=item.sample_cursor,
                ),
            )
        )

        return analytics.review(
            result=report,
            topic=identity,
            direction=isinstance(item, ReviewDirections),
        )

    async def _personal(
        self, *, item: UserConstellation | TrendOrigins
    ) -> Data:
        period = item.period.period()
        window = Overview(period=period, bucket="month")

        if window.edges or period.start.day != 1 or period.end.day != 1:
            raise ValueError("Full UTC months required")

        result = await self._analytics.act(
            command=AnalyticsCm(
                guild_id=int(item.guild_id),
                window=window,
                author=int(item.user_id)
                if isinstance(item, UserConstellation)
                else None,
                metric=item.rank_by if isinstance(item, SimilarUsers) else None,
                origins=isinstance(item, TrendOrigins),
                topic=int(item.topic_id)
                if isinstance(item, TrendOrigins) and item.topic_id
                else None,
                limit=item.limit,
            )
        )

        if isinstance(item, (SimilarUsers, TrendOrigins)):
            return personal.comparisons(
                result=result,
                window=window,
                metric=item.rank_by if isinstance(item, SimilarUsers) else None,
                author=item.user_id if isinstance(item, SimilarUsers) else None,
            )

        return personal.render(
            result=result,
            window=window,
            author=item.user_id,
            limit=item.limit,
            evolution=isinstance(item, UserEvolution),
        )

    async def _topics(
        self,
        *,
        item: ServerOverview
        | TopicDetails
        | TopicEvolution
        | DirectionDetails
        | DirectionEvolution,
    ) -> Data:
        evolution = isinstance(item, (TopicEvolution, DirectionEvolution))
        direction = isinstance(item, (DirectionDetails, DirectionEvolution))
        identity = None

        if isinstance(item, (DirectionDetails, DirectionEvolution)):
            identity = item.direction_id

        elif isinstance(item, (TopicDetails, TopicEvolution)):
            identity = item.topic_id

        window = Overview(
            period=item.period.period(),
            bucket="month"
            if isinstance(item, (TopicEvolution, DirectionEvolution))
            else item.bucket,
        )
        report = await self._analytics.act(
            command=AnalyticsCm(
                guild_id=int(item.guild_id),
                window=window,
                topic=int(identity) if identity else None,
                direction=direction,
                evolution=evolution,
                compare=isinstance(item, ServerOverview)
                and item.compare_to is not None,
                seed=item.seed
                if isinstance(item, (TopicDetails, DirectionDetails))
                else None,
                limit=item.limit if isinstance(item, ServerOverview) else 1,
            ),
        )

        if identity:
            render = analytics.evolution if evolution else analytics.details

            return render(
                result=report,
                window=window,
                topic=identity,
                direction=direction,
            )

        return analytics.overview(
            result=report,
            window=window,
        )

    async def _analytics_report(
        self,
        *,
        item: AnalyticsStatus,
    ) -> Data:
        if isinstance(item, (ReviewTopics, ReviewDirections)):
            return await self._review(item=item)

        if isinstance(
            item,
            (
                ServerOverview,
                TopicDetails,
                TopicEvolution,
                DirectionEvolution,
                DirectionDetails,
            ),
        ):
            return await self._topics(item=item)

        if isinstance(item, (UserConstellation, TrendOrigins)):
            return await self._personal(item=item)

        report = await self._analytics.act(
            command=AnalyticsCm(guild_id=int(item.guild_id))
        )

        return analytics.status(result=report)
