from dataclasses import dataclass
from datetime import (
    UTC,
    datetime,
)

from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.contracts.history import (
    Cursor,
    Gap,
)
from modules.discord.application.contracts.sources import (
    DirectoryEntry,
    Source,
)
from modules.discord.application.interfaces.history import (
    Connection,
    IHistory,
)
from modules.discord.application.interfaces.queries.history import (
    IHistoryQueries,
)
from modules.discord.application.interfaces.queries.search import ISearchQueries
from modules.discord.application.services.history_progress import (
    HistoryProgress,
    Progress,
)
from modules.discord.application.services.schedule import Schedule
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
class DiagnosticsCm(BaseCm):
    sources: frozenset[Source] | None = None


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class DiagnosticsRs(BaseRs):
    progress: dict[Source, Progress]
    retries: dict[Source, datetime]
    directory: tuple[DirectoryEntry, ...]
    connection: Connection
    channels: tuple[Cursor, ...]
    gaps: tuple[Gap, ...]
    errors: tuple[tuple[Source, str], ...]


@dataclass(kw_only=True)
class DiagnosticsUc(BaseUc[DiagnosticsCm, DiagnosticsRs]):
    _search: ISearchQueries
    _session: AsyncSession
    _queries: IHistoryQueries
    _history: IHistory
    _readable: ReadableSourcesUc
    _progress: HistoryProgress
    _schedule: Schedule

    async def act(
        self,
        *,
        command: DiagnosticsCm,
    ) -> DiagnosticsRs:
        access = await self._readable.act(
            command=ReadableSourcesCm(sources=command.sources)
        )

        async with self._session.begin():
            directory = await self._search.directory(sources=access.sources)

            channels = tuple(
                c
                for c in await self._queries.cursors()
                if c.source in access.sources
            )

            gaps = await self._queries.gaps(
                channels=[s.channel_id for s in access.sources],
            )

        return DiagnosticsRs(
            progress=self._progress.snapshot(
                sources=access.sources,
                at=datetime.now(UTC),
            ),
            retries={
                s: retry
                for s, retry in self._schedule.retries.items()
                if s in access.sources
            },
            directory=tuple(e for e in directory if e.source in access.sources),
            connection=self._history.status(),
            channels=channels,
            gaps=gaps,
            errors=tuple(
                (s, e)
                for s, e in self._schedule.errors.items()
                if s in access.sources
            ),
        )
