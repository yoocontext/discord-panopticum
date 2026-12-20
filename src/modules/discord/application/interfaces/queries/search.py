from typing import Protocol

from modules.discord.application.contracts.catalog import Catalog
from modules.discord.application.contracts.search import (
    Filters,
    LexicalMode,
    Match,
    Surroundings,
)
from modules.discord.application.contracts.sources import (
    DirectoryEntry,
    Source,
)
from modules.discord.application.contracts.statistics import Period


class ISearchQueries(Protocol):
    async def directory(
        self,
        *,
        sources: frozenset[Source],
    ) -> tuple[DirectoryEntry, ...]: ...

    def catalog(
        self,
        *,
        sources: frozenset[Source],
        since_id: int,
        filters: Filters,
    ) -> Catalog: ...

    async def find(
        self,
        *,
        sources: frozenset[Source],
        since_id: int,
        filters: Filters,
        mode: LexicalMode,
        query: str,
        limit: int,
    ) -> tuple[Match, ...]: ...

    async def surroundings(
        self,
        *,
        source: Source,
        since_id: int,
        message_id: int,
        period: Period | None,
    ) -> Surroundings | None: ...
