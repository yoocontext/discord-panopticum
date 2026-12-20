from sqlalchemy import RowMapping

from modules.intelligence.application.contracts.embedding import (
    FileKind,
    Page,
    Part,
    Source,
)


def page(
    *,
    rows: list[RowMapping],
) -> Page:
    pending = tuple(
        Part(
            source=Source(
                guild_id=r["guild_id"],
                channel_id=r["channel_id"],
            ),
            message_id=r["message_id"],
            attachment_id=r["attachment_id"],
            kind=FileKind(r["kind"]),
            size=r["size"],
            version=r["version"],
            content=r["content"] if r["attachment_id"] is None else "",
        )
        for r in rows
        if r["stale"]
    )

    return Page(
        pending=pending,
        cursor=(rows[-1]["channel_id"], rows[-1]["message_id"])
        if rows
        else None,
    )
