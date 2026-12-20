from sqlalchemy import RowMapping

from modules.intelligence.application.contracts.analytics import (
    Activity,
    CoverageDay,
)


def coverage(
    *,
    row: RowMapping,
) -> CoverageDay:
    return CoverageDay(
        day=row.day,
        built=row.built,
        synced=row.synced,
        gap=row.gap,
        latest=row.latest,
        texts=int(row.texts),
        indexed=int(row.indexed),
        failed=int(row.failed),
    )


def activity(
    *,
    row: RowMapping,
) -> Activity:
    return Activity(
        bucket=row.bucket,
        messages=int(row.messages),
        authors=row.authors,
        active_days=row.active_days,
        texts=int(row.texts),
        indexed=int(row.indexed),
        failed=int(row.failed),
    )
