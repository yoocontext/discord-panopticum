from collections import Counter, defaultdict
from itertools import groupby
from operator import attrgetter

import numpy as np

from modules.intelligence.application.contracts.personal import (
    Interest,
    Observation,
)


def constellation(
    *,
    observations: list[Observation],
    similarity: float,
) -> list[Interest]:
    result: list[Interest] = []

    for author, rows in groupby(observations, key=attrgetter("author")):
        result.extend(
            _group(
                author=author,
                rows=list(rows),
                similarity=similarity,
            )
        )

    return result


def _group(
    *,
    author: int,
    rows: list[Observation],
    similarity: float,
) -> list[Interest]:
    # keep the first turn fixed so a chain of weak matches cannot move the seed
    dimension = next((len(r.point) for r in rows if r.point), 0)
    seeds = np.empty((len(rows), dimension), dtype=np.float32)
    ids: list[int] = []
    new: dict[int, list[float]] = {}
    topics: dict[int, Counter[int]] = defaultdict(Counter)
    sums: dict[int, np.ndarray[tuple[int], np.dtype[np.float32]]] = {}

    for row in rows:
        identity = 0

        if row.point:
            point = np.asarray(row.point, dtype=np.float32)

            if row.prior:
                seeds[len(ids)] = point
                ids.append(row.identity)
                continue

            scores = seeds[: len(ids)] @ point
            best = int(scores.argmax()) if ids else 0

            if ids and scores[best] >= similarity:
                identity = ids[best]
            else:
                identity = row.identity
                seeds[len(ids)] = point
                ids.append(identity)
                new[identity] = row.point

            sums[identity] = sums.get(identity, np.zeros_like(point)) + point

        topics[identity][row.topic] += 1

    return [
        Interest(
            author=author,
            identity=key,
            turns=counts.total(),
            topics=dict(counts),
            anchor=new.get(key),
            center=sums[key].tolist() if key else None,
        )
        for key, counts in topics.items()
    ]
