"""Segment sampled channel turns and construct comparable author views."""

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import bench
import numpy as np
from sample import (
    inputs,
    sample,
)
from scoring import cohorts
from sklearn.preprocessing import normalize


@dataclass(kw_only=True)
class Unit:
    anchor: str
    context: str
    discussion: str
    own: str
    others: str
    start: float
    end: float


def segment(
    *,
    data: list,
    vectors: np.ndarray,
) -> list:
    centered = normalize(vectors - vectors.mean(axis=0))
    recent = defaultdict(list)
    seen = {}
    groups = []
    membership = {}

    for i, turn in enumerate(data):
        msg = turn[0][0]
        history = recent[msg.channel]
        targets = {m.parent for m, _ in turn if m.kind == 19 or m.parent}
        options = []

        for j in history[-6:]:
            group = membership[j]
            gap = msg.time - data[j][-1][0].time

            if len(group) >= 6 or msg.time - data[group[0]][0][0].time > 180:
                continue

            if targets:
                if len(targets) == 1 and seen.get(next(iter(targets))) == j:
                    options.append((1.0, j))

                continue

            similarity = float(centered[i] @ centered[j])

            if gap <= 60 and (
                similarity >= 0.12 or (gap <= 12 and similarity >= 0.02)
            ):
                options.append((similarity - gap / 600, j))

        if options:
            selected = membership[max(options)[1]]
        else:
            selected = []
            groups.append(selected)

        selected.append(i)
        membership[i] = selected
        history.append(i)

        for item, _ in turn:
            seen[item.key] = i

    return groups


def views(
    *,
    data: list,
    texts: list,
    groups: list,
    matrix: np.ndarray,
) -> list:
    result = []
    authors = [turn[0][0].author for turn in data]

    for ix in cohorts(data=data):
        author = authors[ix[0]]
        units = []

        for group in groups:
            own = [i for i in group if authors[i] == author]
            other = [i for i in group if authors[i] != author]

            if not own or not other:
                continue

            anchor = max(own, key=lambda i: len(texts[i].split()))
            peer = max(other, key=lambda j: float(matrix[anchor] @ matrix[j]))

            units.append(
                Unit(
                    anchor=texts[anchor],
                    context=texts[anchor] + "\n" + texts[peer],
                    discussion="\n".join(texts[i] for i in group),
                    own="\n".join(texts[i] for i in own),
                    others="\n".join(texts[i] for i in other),
                    start=data[group[0]][0][0].time,
                    end=data[group[-1]][-1][0].time,
                ),
            )

        result.append(units)

    return result


def prepare(
    *,
    offset: int,
    cache: Path | None,
) -> tuple:
    data = sample(offset=offset)
    texts = inputs(data=data)

    matrix = bench.embeddings(
        texts=texts,
        cache=cache / f"{offset}.npz" if cache else None,
    )

    groups = segment(
        data=data,
        vectors=matrix,
    )

    panels = views(
        data=data,
        texts=texts,
        groups=groups,
        matrix=matrix,
    )

    lookup = dict(zip(texts, matrix, strict=True))
    extra = sorted(
        {
            text
            for panel in panels
            for u in panel
            for text in (u.context, u.discussion, u.own)
            if text not in lookup
        }
    )

    encoded = bench.embeddings(
        texts=extra,
        cache=cache / f"extra{offset}.npz" if cache else None,
    )

    lookup.update(zip(extra, encoded, strict=True))

    counts = {
        "turns": len(data),
        "groups": len(groups),
        "multi_author": sum(
            len({data[i][0][0].author for i in group}) > 1 for group in groups
        ),
        "joined_by_reply": sum(
            any(m.kind == 19 or m.parent is not None for m, _ in data[i])
            for group in groups
            for i in group[1:]
        ),
        "panels": list(map(len, panels)),
        "additional_inputs": len(extra),
        "multiple_own": sum(
            u.own != u.anchor for panel in panels for u in panel
        ),
    }

    return panels, lookup, counts
