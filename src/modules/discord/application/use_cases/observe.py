from dataclasses import dataclass
from datetime import (
    UTC,
    datetime,
)

from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.contracts.history import (
    Message,
    Origin,
    State,
)
from modules.discord.application.contracts.sources import (
    ReadingScope,
    Source,
)
from modules.discord.application.interfaces.history import (
    IHistory,
    UnavailableError,
)
from modules.discord.application.interfaces.queries.history import (
    IHistoryQueries,
)
from modules.discord.application.services.projection import Projection
from modules.discord.application.services.schedule import (
    Policy,
    Schedule,
)
from seedwork.application.command import BaseCm
from seedwork.application.result import BaseRs
from seedwork.application.use_case import BaseUc


@dataclass(frozen=True, slots=True, kw_only=True)
class ObserveCm(BaseCm):
    source: Source
    message: Message | None = None
    refresh_id: int | None = None
    deleted: frozenset[int] = frozenset()
    pins: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class ObserveRs(BaseRs):
    changed: frozenset[int] = frozenset()


@dataclass(kw_only=True)
class ObserveUc(BaseUc[ObserveCm, ObserveRs]):
    _scope: ReadingScope
    _session: AsyncSession
    _queries: IHistoryQueries
    _history: IHistory
    _projection: Projection
    _schedule: Schedule
    _policy: Policy

    async def act(
        self,
        *,
        command: ObserveCm,
    ) -> ObserveRs:
        source = command.source

        if source not in self._scope.sources or self._scope.reader_id is None:
            return ObserveRs()

        if command.refresh_id is not None:
            try:
                return await self._refresh(
                    source=source,
                    message_id=command.refresh_id,
                    reader=self._scope.reader_id,
                )

            except UnavailableError as error:
                if error.reason != "unsupported":
                    self._schedule.invalidate(lost=True)

                return ObserveRs()

        async with self._session.begin():
            return await self._record(
                command=command,
                origin=Origin.GATEWAY,
            )

    async def _refresh(
        self,
        *,
        source: Source,
        message_id: int,
        reader: int,
    ) -> ObserveRs:
        while True:
            async with self._session.begin():
                cursor = await self._queries.lock(source=source)

                if not cursor or message_id < cursor.since_id:
                    return ObserveRs()

                previous = await self._queries.snapshot(
                    source=source,
                    ids=[message_id],
                )

            if previous.deleted:
                return ObserveRs()

            await self._history.channel(
                source=source,
                reader_id=reader,
            )
            original = await self._history.original(
                source=source,
                message_id=message_id,
            )

            await self._history.channel(
                source=source,
                reader_id=reader,
            )

            update = ObserveCm(
                source=source,
                message=original.message if original else None,
                deleted=frozenset() if original else frozenset({message_id}),
            )

            async with self._session.begin():
                await self._queries.lock(source=source)
                latest = await self._queries.snapshot(
                    source=source,
                    ids=[message_id],
                )

                if latest == previous:
                    return await self._record(
                        command=update,
                        origin=Origin.REFRESH,
                    )

    async def _record(
        self,
        *,
        command: ObserveCm,
        origin: Origin,
    ) -> ObserveRs:
        source = command.source
        cursor = await self._queries.lock(source=source)

        if not cursor or (
            cursor.state == State.BLOCKED and not command.deleted
        ):
            return ObserveRs()

        if command.pins:
            await self._queries.pins(
                source=source,
                values=None,
            )

            return ObserveRs()

        at = datetime.now(UTC)

        result = await self._projection.apply(
            source=source,
            since_id=max(cursor.since_id, self._policy.since_id(at=at)),
            messages=(command.message,) if command.message else (),
            deleted=command.deleted,
            origin=origin,
            at=at,
        )

        return ObserveRs(changed=result.changed)
