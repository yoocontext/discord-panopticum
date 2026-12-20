from dataclasses import dataclass
from enum import (
    IntEnum,
    StrEnum,
)

from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.api import (
    CatalogCm,
    CatalogUc,
    Filters,
    LexicalMode,
    LookupCm,
    LookupUc,
    Match,
    Source,
)
from modules.intelligence.application.contracts.embedding import (
    Profile,
    SemanticUnavailableError,
)
from modules.intelligence.application.interfaces.encoder import IEncoder
from modules.intelligence.application.interfaces.queries.embeddings import (
    IEmbeddings,
)
from seedwork.application.command import BaseCm
from seedwork.application.result import BaseRs
from seedwork.application.use_case import BaseUc


class SearchMode(StrEnum):
    EXACT = "exact"
    FTS = "fts"
    SEMANTIC = "semantic"


class Material(IntEnum):
    TEXT = 0
    IMAGE = 1
    VIDEO = 3


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class SearchCm(BaseCm):
    query: str
    mode: SearchMode
    filters: Filters = Filters()
    sources: frozenset[Source] | None = None
    limit: int = 20
    materials: frozenset[Material] = frozenset(Material)

    def __post_init__(self) -> None:
        if not self.query.strip() or not 1 <= self.limit <= 100:
            raise ValueError("Expected text and a limit between 1 and 100")


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class SearchRs(BaseRs):
    matches: tuple[Match, ...]
    missing: int = 0
    unsupported: int = 0


@dataclass(kw_only=True)
class SearchUc(BaseUc[SearchCm, SearchRs]):
    _lookup: LookupUc
    _catalog: CatalogUc
    _profile: Profile
    _session: AsyncSession
    _encoder: IEncoder
    _queries: IEmbeddings

    async def act(
        self,
        *,
        command: SearchCm,
    ) -> SearchRs:
        if command.mode == SearchMode.SEMANTIC:
            return await self._semantic(command=command)

        result = await self._lookup.act(
            command=LookupCm(
                query=command.query,
                sources=command.sources,
                mode=LexicalMode(command.mode.value),
                filters=command.filters,
                limit=command.limit,
            )
        )

        return SearchRs(matches=result.matches)

    async def _semantic(
        self,
        *,
        command: SearchCm,
    ) -> SearchRs:
        if not self._profile.enabled:
            raise SemanticUnavailableError("Enable local message_search first")

        scope = CatalogCm(
            sources=self._profile.sources
            if command.sources is None
            else self._profile.sources & command.sources,
            filters=command.filters,
        )
        access = await self._catalog.act(command=scope)

        if access.catalog is None:
            return SearchRs(matches=())

        (vector,) = await self._encoder.texts(
            texts=[command.query],
            query=True,
        )

        async with self._session.begin():
            ranking = await self._queries.rank(
                catalog=access.catalog,
                profile=self._profile,
                vector=vector,
                limit=command.limit,
                kinds=frozenset(int(k) for k in command.materials),
            )

        current = await self._catalog.act(command=scope)

        if not access.sources <= current.sources:
            return SearchRs(matches=())

        return SearchRs(
            matches=ranking.matches,
            missing=ranking.missing,
            unsupported=ranking.unsupported,
        )
