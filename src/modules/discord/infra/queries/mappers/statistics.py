from sqlalchemy.engine import RowMapping

from modules.discord.application.contracts.statistics import (
    Activity,
    Population,
)
from modules.discord.application.interfaces.queries.statistics import Span


def activity(
    *,
    row: RowMapping,
) -> Activity:
    return Activity(
        channel_id=row.channel_id,
        day=row.day,
        messages=row.messages,
        files=row.files,
    )


def population(
    *,
    row: RowMapping,
) -> Population:
    return Population(
        at=row.measured_at,
        total=row.total,
        approximate=row.approximate,
    )


def span(
    *,
    row: RowMapping,
) -> Span:
    return Span(
        start=row.lo,
        end=row.hi,
        count=row.n,
        user_id=row.uid,
        name=row.label,
    )
