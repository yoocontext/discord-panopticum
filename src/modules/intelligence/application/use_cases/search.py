from dataclasses import dataclass
from enum import StrEnum

from modules.discord.application.api import (
    Filters,
    LexicalMode,
    LookupCm,
    LookupUc,
    Match,
)
from seedwork.application.command import BaseCm
from seedwork.application.result import BaseRs
from seedwork.application.use_case import BaseUc


class SearchMode(StrEnum):
    EXACT = "exact"
    FTS = "fts"
    SEMANTIC = "semantic"


class SemanticUnavailableError(Exception):
    pass


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchCm(BaseCm):
    query: str
    mode: SearchMode
    filters: Filters = Filters()
    limit: int = 20


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchRs(BaseRs):
    matches: tuple[Match, ...]


@dataclass(kw_only=True)
class SearchUc(BaseUc[SearchCm, SearchRs]):
    _lookup: LookupUc

    async def act(
        self,
        *,
        command: SearchCm,
    ) -> SearchRs:
        if command.mode == SearchMode.SEMANTIC:
            raise SemanticUnavailableError(
                "Vector search requires profile message_search"
            )

        result = await self._lookup.act(
            command=LookupCm(
                query=command.query,
                mode=LexicalMode(command.mode.value),
                filters=command.filters,
                limit=command.limit,
            )
        )

        return SearchRs(matches=result.matches)
