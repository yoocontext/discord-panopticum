from sqlalchemy import RowMapping

from modules.intelligence.application.contracts.excerpts import Quote


def quote(
    *,
    row: RowMapping,
) -> Quote:
    return Quote(
        topic=row["topic"],
        discussion=row["discussion"],
        channel=row["channel_id"],
        turn=row["turn_id"],
        message=row["message_id"],
        reply=row["reply_to_id"],
        author=row["author_id"],
        name=row["name"],
        content=row["content"],
        focal=row["focal"],
    )
