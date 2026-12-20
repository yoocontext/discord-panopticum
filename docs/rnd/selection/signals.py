"""Measure independent evidence for a candidate triangle."""

from dataclasses import dataclass

import numpy as np
from evaluate import triples
from sample import inputs
from sklearn.preprocessing import normalize
from study import eligible
from topics import evidence


@dataclass(kw_only=True)
class Candidate:
    row: tuple
    indices: tuple
    strength: float
    weight: float
    gap: float
    confidence: float


def candidates(*, group: list, matrix: np.ndarray) -> list[Candidate]:
    texts = inputs(data=group)
    stamps = np.array([t[0][0].time for t in group])
    mask = eligible(texts=texts, stamps=stamps)
    weights, scores = evidence(texts=texts, matrix=matrix)
    centered = normalize(matrix - matrix.mean(axis=0))
    semantic = centered @ centered.T
    lexical = (scores - 0.65 * semantic) / 0.35

    triangles = triples(
        texts=list(range(len(group))),
        mask=mask,
        scores=scores,
        limit=10,
    )

    rows = []
    for triangle in triangles:
        ix = np.array(triangle)
        edges = (ix, np.roll(ix, 1))
        # every vertex needs lexical support from at least one other vertex
        overlaps = lexical[edges]
        support = np.median(overlaps)
        confidence = 0.65 * semantic[edges].min() + 0.35 * support

        rows.append(
            Candidate(
                indices=triangle,
                row=tuple(texts[p] for p in ix),
                strength=scores[edges].min(),
                weight=weights[ix].min(),
                gap=np.diff(stamps[ix]).min() / 86400,
                confidence=confidence,
            ),
        )

    return rows
