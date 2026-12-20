from sqlalchemy import RowMapping

from modules.intelligence.application.contracts.analytics import CoverageDay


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
