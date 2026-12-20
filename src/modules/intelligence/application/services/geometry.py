import math
import re
from collections import Counter
from importlib import import_module

import numpy as np

from modules.intelligence.application.contracts.embedding import Vector
from modules.intelligence.application.contracts.selection import Point


def centroid(
    *,
    points: list[Point],
) -> Vector | None:
    vectors = [p.vector for p in points if p.vector]

    if not vectors:
        return None

    center = np.mean(np.asarray(vectors, dtype=np.float64), axis=0)
    length = float(np.linalg.norm(center))

    if length == 0:
        return None

    return tuple(float(x) for x in center / length)


def similarity(
    *,
    left: Vector,
    right: Vector,
) -> float:
    return min(
        1.0, max(-1.0, sum(x * y for x, y in zip(left, right, strict=True)))
    )


def clusters(
    *,
    points: list[Point],
) -> dict[str, list[Point]]:
    # atlas hybrid distance, adapted to individual indexed messages
    indexed = [p for p in points if p.vector]
    words = [
        re.findall(r"\w+", (p.record.message.content or "").lower())
        for p in indexed
    ]
    terms = [{w for w in row if len(w) >= 3} for row in words]
    freq = Counter(word for row in terms for word in row)
    n = len(terms)
    keep = [
        i
        for i, row in enumerate(terms)
        if len(words[i]) >= 4
        and len(row) >= 2
        and sum(math.log((n + 1) / (freq[w] + 1)) for w in sorted(row))
        >= 0.65 * 2 * math.log(n + 1)
    ]

    if len(keep) < 3:
        return {}

    matrix = np.asarray([p.vector for p in indexed], dtype=np.float64)
    centered = matrix[keep] - matrix.mean(axis=0)
    centered /= np.maximum(
        np.linalg.norm(
            centered,
            axis=1,
            keepdims=True,
        ),
        1e-12,
    )

    features = import_module("sklearn.feature_extraction.text")
    tfidf = features.TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
    ).fit_transform([" ".join(sorted(row)) for row in terms])[keep]
    scores = 0.65 * (centered @ centered.T) + 0.35 * (tfidf @ tfidf.T).toarray()
    distance = np.clip(1 - scores, 0.0, 2.0)
    np.fill_diagonal(distance, 0.0)
    labels = (
        import_module("sklearn.cluster")
        .HDBSCAN(
            metric="precomputed",
            min_cluster_size=3,
            min_samples=2,
        )
        .fit_predict(distance)
    )
    groups: dict[str, list[Point]] = {}

    for i, label in zip(keep, labels, strict=True):
        if label >= 0:
            groups.setdefault(str(label), []).append(indexed[i])

    return groups
