from dataclasses import dataclass
from datetime import (
    UTC,
    datetime,
    timedelta,
)

from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.contracts.sources import ReadingScope
from modules.discord.application.contracts.statistics import (
    Activity,
    Load,
    Period,
    Population,
    Standing,
)
from modules.discord.application.contracts.voice import VoiceAccess
from modules.discord.application.interfaces.queries.statistics import (
    IStatisticsQueries,
)
from modules.discord.application.services.schedule import Policy
from modules.discord.application.services.voice_statistics import (
    load,
    standings,
)
from modules.discord.application.use_cases.readable_sources import (
    ReadableSourcesCm,
    ReadableSourcesUc,
)
from seedwork.application.command import BaseCm
from seedwork.application.result import BaseRs
from seedwork.application.use_case import BaseUc


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class StatisticsCm(BaseCm):
    guild_id: int
    period: Period
    channels: frozenset[int] | None = None
    ranking: bool = False


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class StatisticsRs(BaseRs):
    channels: int
    population: Population | None
    messages: int
    files: int
    activity: tuple[Activity, ...]
    history_incomplete: bool
    voice: Load
    ranking: tuple[Standing, ...] | None
    named_observed: timedelta | None
    ranking_incomplete: bool | None


@dataclass(kw_only=True)
class StatisticsUc(BaseUc[StatisticsCm, StatisticsRs]):
    _policy: Policy
    _session: AsyncSession
    _scope: ReadingScope
    _readable: ReadableSourcesUc
    _queries: IStatisticsQueries
    _access: VoiceAccess

    async def act(
        self,
        *,
        command: StatisticsCm,
    ) -> StatisticsRs:
        if (
            command.ranking
            and command.guild_id not in self._access.named_guilds
        ):
            raise PermissionError("Named reports disabled")

        candidates = frozenset(
            s
            for s in self._scope.sources
            if s.guild_id == command.guild_id
            and (command.channels is None or s.channel_id in command.channels)
        )
        allowed = await self._readable.act(
            command=ReadableSourcesCm(sources=candidates)
        )

        if not allowed.sources:
            raise PermissionError("No accessible sources")

        cutoff = datetime.now(UTC) - timedelta(
            days=self._policy.retention_days or 0
        )

        async with self._session.begin():
            sample = await self._queries.sample(
                guild_id=command.guild_id,
                ids=frozenset(s.channel_id for s in allowed.sources),
                period=command.period,
                cutoff=cutoff,
                named=command.ranking,
            )

        coverage = (
            load(
                sample=sample,
                period=command.period,
                named_only=True,
            )
            if command.ranking
            else None
        )

        return StatisticsRs(
            channels=len(allowed.sources),
            population=sample.population,
            messages=sum(a.messages for a in sample.activity),
            files=sum(a.files for a in sample.activity),
            activity=sample.activity,
            history_incomplete=sample.incomplete
            or command.period.start < cutoff,
            voice=load(
                sample=sample,
                period=command.period,
            ),
            ranking=standings(
                spans=sample.spans,
                timezone=command.period.timezone,
            )
            if command.ranking
            else None,
            named_observed=coverage.observed if coverage else None,
            ranking_incomplete=coverage.incomplete if coverage else None,
        )
