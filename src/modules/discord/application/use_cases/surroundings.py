from dataclasses import dataclass
from datetime import (
    UTC,
    datetime,
)

from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.contracts.history import check_id
from modules.discord.application.contracts.search import Surroundings
from modules.discord.application.contracts.sources import Source
from modules.discord.application.contracts.statistics import Period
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
class SurroundingsCm(BaseCm):
    source: Source
    message_id: int
    period: Period | None = None

    def __post_init__(self) -> None:
        check_id(value=self.message_id)


@dataclass(frozen=True, slots=True, kw_only=True)
class SurroundingsRs(BaseRs):
    window: Surroundings | None = None


@dataclass(kw_only=True)
class SurroundingsUc(BaseUc[SurroundingsCm, SurroundingsRs]):
    _session: AsyncSession
    _queries: ISearchQueries
    _history: IHistory
    _readable: ReadableSourcesUc
    _policy: Policy

    async def act(
        self,
        *,
        command: SurroundingsCm,
    ) -> SurroundingsRs:
        access = ReadableSourcesCm(sources=frozenset({command.source}))

        if not await self._allowed(access=access):
            return SurroundingsRs()

        async with self._session.begin():
            await self._session.connection(
                execution_options={"isolation_level": "REPEATABLE READ"}
            )
            window = await self._queries.surroundings(
                source=command.source,
                message_id=command.message_id,
                period=command.period,
                since_id=self._policy.since_id(at=datetime.now(UTC)),
            )

        if not await self._allowed(access=access):
            return SurroundingsRs()

        return SurroundingsRs(window=window)

    async def _allowed(
        self,
        *,
        access: ReadableSourcesCm,
    ) -> bool:
        return self._history.status().content and bool(
            (await self._readable.act(command=access)).sources
        )
