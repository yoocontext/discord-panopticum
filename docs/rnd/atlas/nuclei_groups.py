import re
from itertools import combinations

import numpy as np
from discovery import exemplars
from sklearn.cluster import HDBSCAN
from topics import evidence, terms


def groups(*, texts, matrix, stamps):
    weights, scores = evidence(texts=texts, matrix=matrix)
    ix = [
        i
        for i, t in enumerate(texts)
        if weights[i] >= 0.65
        and len(re.findall(r"\w+", t)) >= 4
        and len(terms(text=t)) >= 2
    ]
    if len(ix) < 3:
        return []
    distance = np.clip(1 - scores[np.ix_(ix, ix)], 0, 2)
    np.fill_diagonal(distance, 0)
    labels = HDBSCAN(
        metric="precomputed", min_cluster_size=3, min_samples=2
    ).fit_predict(distance)
    ranked = []
    for label in sorted(set(labels) - {-1}):
        members = [ix[i] for i in np.flatnonzero(labels == label)]
        core = exemplars(
            group=members, scores=scores, stamps=stamps, weights=weights
        )
        if not core:
            continue
        pairs = list(combinations(core, 2))
        words = [terms(text=texts[i]) for i in core]
        overlap = max(
            len(a & b) / len(a | b) for a, b in combinations(words, 2)
        )
        weakest = min(scores[i, j] for i, j in pairs)
        ranked.append((weakest * (1 - overlap), weakest, core, members))
    return sorted(ranked, reverse=True)


def robustness(*, texts, matrix, stamps, seed, ranked):
    rng = np.random.default_rng(seed)
    counts = [[0, 0, 0, 0] for _ in ranked]
    for _ in range(24):
        ix = np.sort(
            rng.choice(len(texts), size=round(0.75 * len(texts)), replace=False)
        )
        subset = groups(
            texts=[texts[i] for i in ix], matrix=matrix[ix], stamps=stamps[ix]
        )
        cores = [set(ix[list(c)]) for _, _, c, _ in subset]
        for (_, _, core, _), row in zip(ranked, counts, strict=True):
            left = set(core).intersection(ix)
            if len(left) >= 2:
                offset = 0 if len(left) == 3 else 2
                row[offset] += int(any(left <= c for c in cores))
                row[offset + 1] += 1
    return counts
