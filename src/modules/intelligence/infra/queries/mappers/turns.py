from sqlalchemy import RowMapping

from modules.intelligence.application.services.turns import Line


def line(*, row: RowMapping) -> Line:
    return Line(
        id=row["message_id"],
        author=row["author_id"],
        reply=row["reply_to_id"],
        content=row["content"],
        segment=row["segment"],
        turn=row["turn_id"] or 0,
    )
