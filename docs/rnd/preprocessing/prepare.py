"""Generate alternative encoder inputs without modifying the source turns."""

import re
from pathlib import Path

import bench
from corpus import rows
from sample import inputs, sample
from scoring import cohorts
from variants import STYLE


def aliases(*, authors: set) -> set:
    names = set()
    for row in rows(
        archive=Path.home() / "Downloads/open-influence-sldr.backup",
        table="ds_message_authors",
    ):
        if row["id"] in authors:
            for field in ("username", "global_name"):
                name = row[field].casefold()
                if re.fullmatch(r"[a-zа-яё0-9_]{4,}", name):
                    names.add(name)

    return names


def clean(*, text: str, names: set) -> str:
    words = re.findall(r"[^\W_]+", text)
    fillers = set(
        "ну вот короче типа просто блин ало алло слушай пацаны ребят "
        "чувак дружище ты тебя тебе тобой твой ваша вы вас вам".split()
    )
    kept = []
    for word in words:
        token = word.casefold()
        if (
            token in names
            or token in fillers
            or any(re.search(p, token) for p in STYLE)
        ):
            continue

        kept.append(word)

    return " ".join(kept)


def split(*, text: str) -> list:
    if len(text.split()) < 10:
        return [text]

    boundaries = r"(?:[.!?;\n]+|,\s+|\s+(?=(?:но|зато|а ещё|а еще|кстати)\s))"
    chunks = []
    current = []
    for part in re.split(boundaries, text, flags=re.I):
        current.extend(part.split())
        if len(current) >= 4:
            chunks.append(" ".join(current))
            current = []

    if len(chunks) < 2:
        return [text]

    if current:
        chunks[-1] += " " + " ".join(current)

    return chunks


def prepare(*, offset: int, cache: Path | None) -> tuple:
    data = sample(offset=offset)
    names = aliases(authors={str(t[0][0].author) for t in data})
    panels = []
    documents = []
    for ix in cohorts(data=data):
        group = [data[i] for i in ix]
        texts = inputs(data=group)
        pieces = [split(text=t) for t in texts]
        variants = {
            "raw": [[t] for t in texts],
            "clean": [[clean(text=t, names=names)] for t in texts],
            "split": pieces,
            "both": [
                [clean(text=p, names=names) for p in parts] for parts in pieces
            ],
        }
        panels.append((group, variants))
        documents.extend(
            p
            for rows_ in variants.values()
            for parts in rows_
            for p in parts
            if p
        )

    unique = list(dict.fromkeys(documents))
    matrix = bench.embeddings(texts=unique, cache=cache)

    return len(data), panels, dict(zip(unique, matrix, strict=True))
