from collections import defaultdict
from datetime import (
    date,
    datetime,
    timedelta,
)
from zoneinfo import ZoneInfo

from modules.discord.application.contracts.statistics import (
    Load,
    Period,
    Standing,
)
from modules.discord.application.interfaces.queries.statistics import (
    Sample,
    Span,
)


def load(
    *,
    sample: Sample,
    period: Period,
    named_only: bool = False,
) -> Load:
    changes: dict[datetime, int] = defaultdict(int)
    coverage: dict[datetime, int] = defaultdict(int)

    for window in sample.windows:
        if named_only and not window.count:
            continue

        coverage[window.start] += 1
        coverage[window.end] -= 1

    for span in sample.spans:
        changes[span.start] += span.count
        changes[span.end] -= span.count

    last = period.start
    active = total = peak = 0
    observed = weighted = timedelta()
    incomplete = False

    for at in sorted(coverage.keys() | changes.keys()):
        if active and at > last:
            observed += at - last
            weighted += (at - last) * total
            peak = max(peak, total)
            incomplete |= active < sample.channels

        active += coverage[at]
        total += changes[at]
        last = at

    return Load(
        observed=observed,
        incomplete=incomplete or observed < period.end - period.start,
        peak=peak if observed else None,
        average=weighted / observed if observed else None,
        current=sample.current,
        verified_at=sample.verified_at,
    )


def standings(
    *,
    spans: tuple[Span, ...],
    timezone: str,
) -> tuple[Standing, ...]:
    zone = ZoneInfo(timezone)
    durations: dict[int, timedelta] = defaultdict(timedelta)
    days: dict[int, set[date]] = defaultdict(set)
    ends: dict[int, datetime] = {}
    names: dict[int, str] = {}

    for span in sorted(spans, key=lambda s: s.start):
        user = span.user_id

        if user is None:
            continue

        start = max(span.start, ends.get(user, span.start))

        if start >= span.end:
            continue

        ends[user] = span.end
        names[user] = span.name or "Участник без имени"
        durations[user] += span.end - start
        day = start.astimezone(zone).date()
        final = (span.end - timedelta(microseconds=1)).astimezone(zone).date()

        while day <= final:
            days[user].add(day)
            day += timedelta(days=1)

    ranking = sorted(durations, key=lambda u: (-durations[u], u))
    rows: list[Standing] = []
    rank = 0

    for index, user in enumerate(ranking, 1):
        if not rows or rows[-1].duration != durations[user]:
            rank = index

        rows.append(
            Standing(
                rank=rank,
                user_id=user,
                name=names[user],
                duration=durations[user],
                active_days=len(days[user]),
            )
        )

    return tuple(rows)
