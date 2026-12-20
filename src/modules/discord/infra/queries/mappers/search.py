from sqlalchemy import RowMapping

from modules.discord.application.contracts.history import (
    Attachment,
    FileKind,
    Message,
)
from modules.discord.application.contracts.search import (
    Match,
    Record,
)
from modules.discord.infra.queries.mappers import history


def message(
    *,
    row: RowMapping,
) -> Message:
    files = tuple(
        Attachment(
            attachment_id=a["attachment_id"],
            filename=a["filename"],
            kind=FileKind(a["kind"]),
            size=a["size"],
        )
        for a in row["files"]
    )

    return history.message(
        row=row,
        files=files,
    )


def match(
    *,
    row: RowMapping,
) -> Match:
    return Match(
        record=Record(
            source=history.source(row=row),
            message=message(row=row),
        ),
        score=row["score"],
        text_match=row["text_match"],
        file_ids=tuple(row["file_ids"] or ()),
        best_file=row.get("best_file"),
    )
