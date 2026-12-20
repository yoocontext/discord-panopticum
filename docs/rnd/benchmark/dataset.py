import csv
import hashlib
from pathlib import Path


def verify(
    *,
    file: Path,
    expected: str,
) -> None:
    with file.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()

    if actual != expected:
        raise ValueError(f"Unexpected SHA-256 for {file.name}")


def read_table(
    *,
    name: str,
) -> list[dict]:
    with Path(__file__).with_name(name).open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def validate(
    *,
    selected: dict,
    labels: dict,
    queries: list,
) -> None:
    if labels.keys() != selected.keys() or len(labels) != 48:
        raise ValueError("Window keys have changed")

    for key, (offset, group) in selected.items():
        row = labels[key]

        if offset != int(row["start"]) or len(row["groups"]) != len(group):
            raise ValueError(f"Window drift: {key}")

        if any(
            not m.text and topic != "?"
            for m, topic in zip(group, row["groups"], strict=True)
        ):
            raise ValueError(f"Unmarked empty message: {key}")

        for j in row["joins"]:
            if (
                not 2 <= j <= len(group)
                or group[j - 1].author != group[j - 2].author
            ):
                raise ValueError(f"Invalid continuation: {key} {j}")

    for q in queries:
        group = selected[q["window"]][1]

        for t in map(int, q["targets"].split(",")):
            if not 1 <= t <= len(group) or not group[t - 1].text:
                raise ValueError(f"Invalid target: {q['window']} {t}")


def load(
    *,
    old: Path,
    new: Path,
) -> tuple[dict, dict, list]:
    from corpus import read_channels
    from sampling import (
        search_pool,
        windows,
    )

    verify(
        file=old,
        expected="001eb10914e53b3e39720e682e61d0512c9f62326dafcb292cecce1836e2f57c",
    )
    verify(
        file=new,
        expected="9c7d0954ef4eebccb20db169749a26fda66e22060f67a0267186fc43faaca809",
    )

    recent = read_channels(
        archive=new,
        prefix="ds_",
    )
    selected = windows(
        older=read_channels(
            archive=old,
            prefix="",
        ),
        recent=recent,
    )
    rows = read_table(name="labels.tsv")
    labels = {
        r["window"]: dict(r, joins=set(map(int, r["continuations"].split(","))))
        for r in rows
    }
    queries = read_table(name="queries.tsv")

    if len(rows) != len(labels) or len({q["query"] for q in queries}) != len(
        queries
    ):
        raise ValueError("Duplicate label or question")

    validate(
        selected=selected,
        labels=labels,
        queries=queries,
    )

    pools = {
        s: search_pool(
            selected=selected,
            recent=recent,
            split=s,
        )
        for s in ("dev", "test")
    }
    ids = {m.key for pool in pools.values() for g in pool.values() for m in g}

    if len(ids) != 4096:
        raise ValueError("Overlapping samples")

    return pools, labels, queries


def fingerprint(
    *,
    pool: dict,
) -> str:
    digest = hashlib.sha256()

    for name, group in pool.items():
        digest.update(name.encode())

        for msg in group:
            digest.update(repr(msg).encode())

    return digest.hexdigest()
