from itertools import combinations

import numpy as np
from discovery import filtered
from topics import evidence


def trials(
    *,
    texts: list,
    matrix: np.ndarray,
    stamps: np.ndarray,
    author: int,
) -> list:
    rng = np.random.default_rng(2700 + author)
    draws = []

    for _ in range(24):
        ix = np.sort(
            rng.choice(len(texts), size=round(0.75 * len(texts)), replace=False)
        )
        subset = [texts[i] for i in ix]

        weights, scores = evidence(
            texts=subset,
            matrix=matrix[ix],
        )

        groups = filtered(
            limit=None,
            scores=scores,
            stamps=stamps[ix],
            weights=weights,
            texts=subset,
        )

        triples = {
            tuple(int(ix[j]) for j in c) for c in groups["density_filtered"]
        }
        pairs = {pair for c in triples for pair in combinations(c, 2)}
        draws.append((set(ix), triples, pairs))

    return draws


def recovery(
    *,
    core: tuple,
    draws: list,
) -> tuple:
    kept = []
    replaced = []

    for available, triples, pairs in draws:
        remaining = tuple(i for i in core if i in available)

        if len(remaining) == 3:
            kept.append(core in triples)

        elif len(remaining) == 2:
            replaced.append(remaining in pairs)

    return len(kept), sum(kept), len(replaced), sum(replaced)


def substitute(
    *,
    core: tuple,
    draws: list,
) -> int | None:
    votes = {}

    for available, triples, _ in draws:
        pair = set(core) & available

        if len(pair) != 2:
            continue

        for triple in triples:
            if pair.issubset(triple):
                (other,) = set(triple) - pair
                votes[other] = votes.get(other, 0) + 1

    return min(votes, key=lambda i: (-votes[i], i), default=None)
