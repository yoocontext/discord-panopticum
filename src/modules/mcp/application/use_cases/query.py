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
    Material,
    Overview,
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
    Item,
    Page,
    Periods,
    Read,
    Search,
    Select,
    ServerOverview,
    Similar,
    Stats,
    SyncStatus,
    TopicDetails,
)
from modules.mcp.application.use_cases.mappers import (
    analytics,
    output,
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

        if isinstance(item, (ServerOverview, TopicDetails)):
            window = Overview(
                period=item.period.period(),
                bucket=item.bucket,
            )
            report = await self._analytics.act(
                command=AnalyticsCm(
                    guild_id=int(item.guild_id),
                    window=window,
                    topic=int(item.topic_id)
                    if isinstance(item, TopicDetails)
                    else None,
                    seed=item.seed if isinstance(item, TopicDetails) else None,
                    limit=item.limit if isinstance(item, ServerOverview) else 1,
                ),
            )

            if isinstance(item, TopicDetails):
                return analytics.details(
                    result=report, window=window, topic=item.topic_id
                )

            return analytics.overview(
                result=report,
                window=window,
            )

        if isinstance(item, AnalyticsStatus):
            report = await self._analytics.act(
                command=AnalyticsCm(guild_id=int(item.guild_id))
            )

            return analytics.status(result=report)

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
