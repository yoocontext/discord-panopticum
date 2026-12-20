from dataclasses import dataclass
from datetime import (
    UTC,
    datetime,
    timedelta,
)
from random import uniform

from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.contracts.history import (
    Cursor,
    Origin,
    Page,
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
from modules.discord.application.services.history_progress import (
    HistoryProgress,
)
from modules.discord.application.services.projection import (
    Applied,
    Projection,
)
from modules.discord.application.services.schedule import (
    Policy,
    Schedule,
)
from modules.discord.application.use_cases.observe import (
    ObserveCm,
    ObserveUc,
)
from seedwork.application.command import BaseCm
from seedwork.application.result import BaseRs
from seedwork.application.use_case import BaseUc


@dataclass(frozen=True, slots=True, kw_only=True)
class SyncCm(BaseCm):
    pass


@dataclass(frozen=True, slots=True, kw_only=True)
class SyncRs(BaseRs):
    worked: bool
    changed: frozenset[int] = frozenset()
    source: Source | None = None


@dataclass(kw_only=True)
class SyncUc(BaseUc[SyncCm, SyncRs]):
    _scope: ReadingScope
    _session: AsyncSession
    _queries: IHistoryQueries
    _history: IHistory
    _projection: Projection
    _schedule: Schedule
    _progress: HistoryProgress
    _policy: Policy
    _observe: ObserveUc

    async def act(
        self,
        *,
        command: SyncCm,
    ) -> SyncRs:
        at = datetime.now(UTC)
        ready = self._history.status().ready
        reader = self._scope.reader_id

        sources = frozenset(
            s
            for s in self._scope.sources
            if s.guild_id not in self._schedule.removed
        )

        positions = await self._reconcile(
            sources=sources,
            at=at,
            ready=ready,
        )

        if not ready or reader is None:
            return SyncRs(worked=False)

        source = self._schedule.choose(
            candidates=sources,
            positions=positions,
            at=at,
        )

        if source is None:
            return SyncRs(worked=False)

        try:
            return await self._step(
                source=source,
                at=at,
                reader=reader,
            )

        except UnavailableError as error:
            await self._retry(
                source=source,
                at=datetime.now(UTC),
                error=error,
            )

            return SyncRs(worked=True)

    async def _reconcile(
        self,
        *,
        sources: frozenset[Source],
        at: datetime,
        ready: bool,
    ) -> dict[Source, Cursor]:
        lost = ready and self._schedule.lost
        generation = self._schedule.generation

        async with self._session.begin():
            positions = {c.source: c for c in await self._queries.cursors()}

            for source in positions.keys() - sources:
                await self._queries.disconnect(source=source)
                del positions[source]

            if lost:
                for source in positions:
                    await self._queries.interrupt(
                        source=source,
                        at=at,
                        reason=1,
                    )

        if lost and generation == self._schedule.generation:
            self._schedule.lost = False

        return positions

    async def _step(
        self,
        *,
        source: Source,
        at: datetime,
        reader: int,
    ) -> SyncRs:
        generation = self._schedule.generation
        channel = await self._history.channel(
            source=source,
            reader_id=reader,
        )

        if generation != self._schedule.generation:
            return SyncRs(worked=True)

        async with self._session.begin():
            await self._queries.register(
                channel=channel,
                since_id=self._policy.since_id(at=at),
                at=at,
            )

            await self._queries.expire(
                source=source,
                since_id=self._policy.since_id(at=at),
            )

            cursor = await self._queries.lock(source=source)
            assert cursor is not None

        self._schedule.verified[source] = at + timedelta(
            seconds=self._policy.check_seconds,
        )

        self._schedule.errors.pop(source, None)
        self._schedule.retries.pop(source, None)

        if cursor.state == State.DONE and not cursor.pins_due:
            return SyncRs(worked=True)

        if cursor.state == State.DONE:
            pins = await self._history.pins(source=source)
            page = None

        else:
            page = await self._history.page(
                source=source,
                before_id=cursor.before_id,
            )
            pins = None

        await self._history.channel(
            source=source,
            reader_id=reader,
        )

        async with self._session.begin():
            current = await self._queries.lock(source=source)

            if (
                current != cursor
                or generation != self._schedule.generation
                or not self._history.status().ready
            ):
                return SyncRs(worked=True)

            if page is None:
                await self._queries.pins(
                    source=source,
                    values=pins,
                )

                return SyncRs(worked=True)

            result = await self._apply(
                cursor=cursor,
                page=page,
            )

        self._progress.committed(
            source=source,
            messages=len(page.ids),
            at=datetime.now(UTC),
        )

        changed = result.changed

        for key in result.ambiguous:
            fresh = await self._observe.act(
                command=ObserveCm(
                    source=source,
                    refresh_id=key,
                ),
            )

            changed |= fresh.changed

        return SyncRs(
            worked=True,
            changed=changed,
            source=cursor.source,
        )

    async def _apply(
        self,
        *,
        cursor: Cursor,
        page: Page,
    ) -> Applied:
        at = datetime.now(UTC)
        before = min(page.ids, default=cursor.before_id)

        if cursor.before_id and any(i >= cursor.before_id for i in page.ids):
            raise UnavailableError(reason="invalid_page")

        result = await self._projection.apply(
            source=cursor.source,
            since_id=cursor.since_id,
            messages=page.messages,
            deleted=frozenset(),
            origin=Origin.HISTORY,
            at=at,
        )

        done = len(page.ids) < 100 or (
            before is not None and before <= cursor.since_id
        )
        state = State.DONE if done else State.LOADING

        if done and cursor.revisit:
            state = State.WAITING
            before = None

        await self._queries.advance(
            source=cursor.source,
            before_id=before,
            state=state,
            at=at,
            revisit=cursor.revisit and not done,
        )

        return result

    async def _retry(
        self,
        *,
        source: Source,
        at: datetime,
        error: UnavailableError,
    ) -> None:
        if error.reason == "rate_limit":
            self._progress.rate_limited(source=source)

        blocked = error.reason in {"forbidden", "missing", "invalid_source"}
        self._schedule.errors[source] = error.reason

        async with self._session.begin():
            cursor = await self._queries.lock(source=source)
            failures = cursor.failures if cursor else 0
            backoff = min(self._policy.max_retry, 2 ** min(16, failures + 1))
            delay = (
                self._policy.check_seconds
                if blocked
                else uniform(
                    backoff / 2,
                    backoff,
                )
            )

            retry = at + timedelta(seconds=max(delay, error.delay or 0))
            self._schedule.retries[source] = retry

            if cursor:
                await self._queries.expire(
                    source=source,
                    since_id=self._policy.since_id(at=at),
                )

                if blocked:
                    await self._queries.interrupt(
                        source=source,
                        at=at,
                        reason=2,
                    )

                await self._queries.failure(
                    source=source,
                    reason=error.reason,
                    retry_at=retry,
                    blocked=blocked,
                    at=at,
                )
