from sqlalchemy import RowMapping

from modules.discord.application.contracts.history import (
    Attachment,
    Cursor,
    FileKind,
    Gap,
    Message,
    State,
)
from modules.discord.application.contracts.sources import Source


def source(
    *,
    row: RowMapping,
) -> Source:
    return Source(
        guild_id=row["guild_id"],
        channel_id=row["channel_id"],
    )


def cursor(
    *,
    row: RowMapping,
) -> Cursor:
    return Cursor(
        source=source(row=row),
        since_id=row["since_id"],
        before_id=row["before_id"],
        state=State(row["state"]),
        checked_at=row["checked_at"],
        next_attempt_at=row["next_attempt_at"],
        failures=row["failures"],
        last_error=row["last_error"],
        revisit=row["revisit"],
        pins_due=row["pins_due"],
    )


def gap(
    *,
    row: RowMapping,
) -> Gap:
    return Gap(
        source=source(row=row),
        from_at=row["from_at"],
        until_at=row["until_at"],
        reason=row["reason"],
    )


def message(
    *,
    row: RowMapping,
    files: tuple[Attachment, ...],
) -> Message:
    return Message(
        message_id=row["message_id"],
        author_id=row["author_id"],
        content=row["content"],
        edited_at=row["edited_at"],
        kind=row["kind"],
        reply_to_id=row["reply_to_id"],
        pinned=row["pinned"],
        attachments=files if row["content"] is not None else None,
    )


def attachment(
    *,
    row: RowMapping,
) -> Attachment:
    return Attachment(
        attachment_id=row["attachment_id"],
        kind=FileKind(row["kind"]),
        size=row["size"],
        filename=row["filename"],
    )
