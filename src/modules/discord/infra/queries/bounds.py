from datetime import (
    UTC,
    datetime,
    timedelta,
)

from modules.discord.application.contracts.statistics import Period


def boundary(
    *,
    at: datetime,
) -> int:
    delta = at - datetime(2015, 1, 1, tzinfo=UTC)
    millis = -(-delta // timedelta(milliseconds=1))

    return min(2**63 - 1, max(0, millis << 22))


def bounds(
    *,
    period: Period | None,
    since_id: int,
) -> tuple[int, int]:
    if period is None:
        return since_id, 2**63 - 1

    return max(since_id, boundary(at=period.start)), boundary(at=period.end)
