from dataclasses import dataclass
from datetime import (
    UTC,
    datetime,
)

from modules.discord.application.contracts.catalog import Catalog
from modules.discord.application.contracts.search import Filters
from modules.discord.application.contracts.sources import Source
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


@dataclass(frozen=True, slots=True, kw_only=True)
class CatalogCm(BaseCm):
    filters: Filters = Filters()
    sources: frozenset[Source] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CatalogRs(BaseRs):
    sources: frozenset[Source]
    catalog: Catalog | None = None


@dataclass(kw_only=True)
class CatalogUc(BaseUc[CatalogCm, CatalogRs]):
    _history: IHistory
    _readable: ReadableSourcesUc
    _policy: Policy
    _queries: ISearchQueries

    async def act(
        self,
        *,
        command: CatalogCm,
    ) -> CatalogRs:
        if not self._history.status().content:
            return CatalogRs(sources=frozenset())

        access = await self._readable.act(
            command=ReadableSourcesCm(sources=command.sources)
        )
        guilds = command.filters.guild_ids
        threads = command.filters.thread_ids
        allowed = frozenset(
            s
            for s in access.sources
            if (guilds is None or s.guild_id in guilds)
            and (threads is None or s.channel_id in threads)
        )

        if not allowed:
            return CatalogRs(sources=allowed)

        return CatalogRs(
            sources=allowed,
            catalog=self._queries.catalog(
                sources=allowed,
                since_id=self._policy.since_id(at=datetime.now(UTC)),
                filters=command.filters,
            ),
        )
