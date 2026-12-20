from dataclasses import dataclass
from datetime import (
    UTC,
    datetime,
)

from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.contracts.search import (
    Filters,
    LexicalMode,
    Match,
)
from modules.discord.application.contracts.sources import (
    ReadingScope,
    Source,
)
from modules.discord.application.interfaces.history import IHistory
from modules.discord.application.interfaces.queries.search import ISearchQueries
from modules.discord.application.services.schedule import Policy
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
class LookupCm(BaseCm):
    query: str
    mode: LexicalMode
    filters: Filters = Filters()
    sources: frozenset[Source] | None = None
    limit: int = 20

    def __post_init__(self) -> None:
        if not self.query.strip() or not 1 <= self.limit <= 100:
            raise ValueError("Expected text and a limit between 1 and 100")


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class LookupRs(BaseRs):
    matches: tuple[Match, ...] = ()


@dataclass(kw_only=True)
class LookupUc(BaseUc[LookupCm, LookupRs]):
    _session: AsyncSession
    _queries: ISearchQueries
    _history: IHistory
    _scope: ReadingScope
    _readable: ReadableSourcesUc
    _policy: Policy

    async def act(
        self,
        *,
        command: LookupCm,
    ) -> LookupRs:
        f = command.filters
        candidates = frozenset(
            s
            for s in self._scope.sources
            if (command.sources is None or s in command.sources)
            and (f.guild_ids is None or s.guild_id in f.guild_ids)
            and (f.thread_ids is None or s.channel_id in f.thread_ids)
        )
        access = await self._readable.act(
            command=ReadableSourcesCm(sources=candidates)
        )

        if not access.sources or not self._history.status().content:
            return LookupRs()

        async with self._session.begin():
            matches = await self._queries.find(
                sources=access.sources,
                since_id=self._policy.since_id(at=datetime.now(UTC)),
                filters=f,
                mode=command.mode,
                query=command.query,
                limit=command.limit,
            )

        visible = await self._readable.act(
            command=ReadableSourcesCm(
                sources=frozenset(m.record.source for m in matches)
            )
        )

        if not self._history.status().content:
            return LookupRs()

        return LookupRs(
            matches=tuple(
                m for m in matches if m.record.source in visible.sources
            )
        )
