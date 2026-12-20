"""Read selected COPY streams without restoring or executing SQL."""

import re
import subprocess
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass(
    slots=True,
    kw_only=True,
)
class Message:
    key: int
    author: int
    channel: int
    time: float
    kind: int
    text: str
    parent: int | None = None


def rows(
    *,
    archive: Path,
    table: str,
) -> Iterator[dict[str, str]]:
    command = ["pg_restore", "-a", "-t", table, "-f", "-", str(archive)]
    fields = []

    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        assert process.stdout

        for line in process.stdout:
            if line.startswith(b"COPY ") and not fields:
                names = line.decode().split(" (")[1].split(") FROM")[0]
                fields = names.replace('"', "").split(", ")

            elif line.startswith(b"\\."):
                fields = []

            elif fields:
                values = line.decode().rstrip("\n").split("\t")

                yield dict(zip(fields, values, strict=True))

    if process.returncode:
        raise RuntimeError(f"pg_restore failed for {table}")


def clean(
    *,
    content: str,
) -> str:
    if content == r"\N":
        return ""

    text = re.sub(r"https?://\S+|<[^>]*>|\\[nrt]", " ", content)

    return " ".join(text.split())


def read_archive(
    *,
    archive: Path,
    prefix: str,
) -> dict[int, Message]:
    messages = {}
    keys = {}

    for row in rows(
        archive=archive,
        table=prefix + "messages",
    ):
        if not row["id"].isdigit():
            continue

        key = int(row["id"])
        keys[row["uid"]] = key

        messages[key] = Message(
            key=key,
            author=0,
            channel=int(row["channel_id"]),
            time=datetime.fromisoformat(row["timestamp"]).timestamp(),
            kind=int(row["type"]),
            text=clean(content=row["content"]),
        )

    authors = "ds_message_authors" if prefix else "authors"

    for row in rows(
        archive=archive,
        table=authors,
    ):
        key = keys.get(row["message_uid"])

        if key and row["id"].isdigit():
            messages[key].author = int(row["id"])

    for row in rows(
        archive=archive,
        table=prefix + "messages_reference",
    ):
        key = keys.get(row["message_uid"])

        if key and messages[key].kind == 19 and row["message_id"].isdigit():
            messages[key].parent = int(row["message_id"])

    return messages


def read_channels(
    *,
    archive: Path,
    prefix: str,
) -> list[list[Message]]:
    channels = defaultdict(list)

    for msg in read_archive(
        archive=archive,
        prefix=prefix,
    ).values():
        channels[msg.channel].append(msg)

    return [
        sorted(group, key=lambda msg: (msg.time, msg.key))
        for group in sorted(
            channels.values(),
            key=len,
            reverse=True,
        )
    ]
