"""Select windows without using topics or predictions."""

import hashlib

from corpus import Message
from windows import sample_set


def categories(
    *,
    group: list[Message],
) -> list[str]:
    authors = len({m.author for m in group})
    empty = sum(not m.text for m in group)
    positions = {m.key: i for i, m in enumerate(group)}
    distant = sum(
        i - positions.get(m.parent, i) >= 3 for i, m in enumerate(group)
    )
    gap = max(b.time - a.time for a, b in zip(group, group[1:]))

    if 2 <= empty <= 5 and gap <= 1800:
        return ["missing"]

    if empty or gap > 86400:
        return []

    if gap >= 1800:
        return ["pause"]

    kinds = []

    if distant >= 2:
        kinds.append("reply")

    if authors >= 5 and gap <= 300:
        kinds.append("crowd")

    if authors == 2 and gap <= 180 and distant == 0:
        kinds.append("duo")

    if sum(len(m.text) >= 80 for m in group) >= 2:
        kinds.append("long")

    return kinds


def candidates_by_kind(
    *,
    messages: list[Message],
    start: int,
    end: int,
    used: set[int],
) -> dict[str, list[int]]:
    pool = {}

    for i in range(start, end - 15, 4):
        group = messages[i : i + 16]

        if any(
            m.kind not in (0, 19) or not m.author or m.key in used
            for m in group
        ):
            continue

        for kind in categories(group=group):
            pool.setdefault(kind, []).append(i)

    return pool


def windows(
    *,
    older: list[list[Message]],
    recent: list[list[Message]],
) -> dict[str, tuple[int, list[Message]]]:
    used = set()

    for broad in (False, True):
        for _, group in sample_set(
            older=older,
            recent=recent,
            broad=broad,
            used=used,
        ):
            used.update(m.key for m in group)

    selected = {}

    for channel, messages in enumerate(recent, 1):
        for split, start, end in (
            ("dev", 0, len(messages) // 2),
            ("test", len(messages) // 2, len(messages)),
        ):
            pool = candidates_by_kind(
                messages=messages,
                start=start,
                end=end,
                used=used,
            )

            reserved = []

            for kind in sorted(pool, key=lambda k: (len(pool[k]), k)):
                candidates = sorted(
                    pool[kind],
                    key=lambda i: hashlib.sha256(f"v1/{i}".encode()).digest(),
                )
                chosen = 0

                for i in candidates:
                    if any(abs(i - j) < 48 for j in reserved):
                        continue

                    reserved.append(i)
                    key = f"{split}.{kind}.{channel}{chosen}"
                    selected[key] = i, messages[i : i + 16]
                    chosen += 1

                    if chosen == 2:
                        break

    return dict(sorted(selected.items()))


def search_pool(
    *,
    selected: dict,
    recent: list[list[Message]],
    split: str,
) -> dict[str, list[Message]]:
    pool = {k: g for k, (_, g) in selected.items() if k.startswith(split + ".")}
    blocked = {m.key for g in pool.values() for m in g}

    for channel, messages in enumerate(recent, 1):
        half = len(messages) // 2
        start, end = (0, half) if split == "dev" else (half, len(messages))

        starts = sorted(
            range(start, end - 15, 16),
            key=lambda i: hashlib.sha256(f"background/{i}".encode()).digest(),
        )

        count = 0

        for i in starts:
            group = messages[i : i + 16]

            if any(m.key in blocked or m.kind not in (0, 19) for m in group):
                continue

            pool[f"{split}.background.{channel}-{count}"] = group
            count += 1

            if count == 52:
                break

    if len(pool) != 128:
        raise ValueError("Incomplete search pool")

    return dict(
        sorted(
            pool.items(),
            key=lambda item: hashlib.sha256(item[0].encode()).digest(),
        )
    )
