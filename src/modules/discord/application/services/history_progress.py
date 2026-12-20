from collections import deque
from dataclasses import (
    dataclass,
    field,
)
from datetime import (
    datetime,
    timedelta,
)

from modules.discord.application.contracts.sources import Source


@dataclass(frozen=True, slots=True, kw_only=True)
class Progress:
    pages: int
    messages: int
    pages_last_minute: int
    messages_last_minute: int
    rate_limits: int
    last_page_at: datetime | None


@dataclass(kw_only=True)
class _Counter:
    pages: int = 0
    messages: int = 0
    rate_limits: int = 0
    last_page_at: datetime | None = None
    recent: deque[tuple[datetime, int]] = field(
        default_factory=deque[tuple[datetime, int]],
    )

    def expire(
        self,
        *,
        at: datetime,
    ) -> None:
        cutoff = at - timedelta(minutes=1)

        while self.recent and self.recent[0][0] <= cutoff:
            self.recent.popleft()


@dataclass(kw_only=True)
class HistoryProgress:
    _counters: dict[Source, _Counter] = field(
        default_factory=dict[Source, _Counter],
        init=False,
    )

    def committed(
        self,
        *,
        source: Source,
        messages: int,
        at: datetime,
    ) -> None:
        counter = self._counters.setdefault(source, _Counter())
        counter.expire(at=at)
        counter.pages += 1
        counter.messages += messages
        counter.last_page_at = at
        counter.recent.append((at, messages))

    def rate_limited(
        self,
        *,
        source: Source,
    ) -> None:
        self._counters.setdefault(source, _Counter()).rate_limits += 1

    def snapshot(
        self,
        *,
        sources: frozenset[Source],
        at: datetime,
    ) -> dict[Source, Progress]:
        result: dict[Source, Progress] = {}

        for source in sources:
            counter = self._counters.get(source, _Counter())
            counter.expire(at=at)

            result[source] = Progress(
                pages=counter.pages,
                messages=counter.messages,
                pages_last_minute=len(counter.recent),
                messages_last_minute=sum(n for _, n in counter.recent),
                rate_limits=counter.rate_limits,
                last_page_at=counter.last_page_at,
            )

        return result
