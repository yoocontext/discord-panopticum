from dataclasses import (
    dataclass,
    field,
)
from datetime import (
    UTC,
    datetime,
    timedelta,
)

from modules.discord.application.contracts.history import (
    Cursor,
    State,
)
from modules.discord.application.contracts.sources import Source


@dataclass(frozen=True, slots=True, kw_only=True)
class Policy:
    retention_days: int | None
    check_seconds: float
    max_retry: float

    def since_id(
        self,
        *,
        at: datetime,
    ) -> int:
        if self.retention_days is None:
            return 1

        start = at - timedelta(days=self.retention_days)

        return max(1, (int(start.timestamp() * 1000) - 1420070400000) << 22)


@dataclass(kw_only=True)
class Schedule:
    """Only scheduling hints survive between request scopes."""

    last_guild: int = 0
    verified: dict[Source, datetime] = field(
        default_factory=dict[Source, datetime]
    )
    retries: dict[Source, datetime] = field(
        default_factory=dict[Source, datetime]
    )
    generation: int = 0
    lost: bool = True
    removed: set[int] = field(default_factory=set[int])
    errors: dict[Source, str] = field(default_factory=dict[Source, str])

    def invalidate(
        self,
        *,
        lost: bool = False,
    ) -> None:
        self.generation += 1
        self.lost |= lost
        self.verified.clear()

    def choose(
        self,
        *,
        candidates: frozenset[Source],
        positions: dict[Source, Cursor],
        at: datetime,
    ) -> Source | None:
        ready: dict[int, list[tuple[datetime, int, Source]]] = {}
        first = datetime.min.replace(tzinfo=UTC)

        for source in candidates:
            cursor = positions.get(source)
            retry = self.retries.get(source)

            if retry and retry > at:
                continue

            if cursor:
                if cursor.next_attempt_at and cursor.next_attempt_at > at:
                    continue

                if (
                    cursor.state == State.DONE
                    and not cursor.pins_due
                    and self.verified.get(source, first) > at
                ):
                    continue

            checked = cursor.checked_at if cursor else None
            ready.setdefault(source.guild_id, []).append(
                (checked or first, source.channel_id, source),
            )

        if not ready:
            return None

        self.last_guild = min(
            (g for g in ready if g > self.last_guild), default=min(ready)
        )

        return min(ready[self.last_guild])[2]
