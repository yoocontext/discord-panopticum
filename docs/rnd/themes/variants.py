"""Re-use encoded turns, fitting every transform inside one author sample."""

import re
from collections import defaultdict

import compact
import numpy as np
from sample import inputs
from sklearn.preprocessing import normalize

STYLE = (
    r"\b(?:бля\w*|еб\w*|ху[йея]\w*|пизд\w*|сука|нах\w*|долб\w*)",
    r"\b(?:бро|брат\w*|чел\w*|кста\w*|типа|короче|ваще|вообще)\b",
    r"\b(?:лол|кек|рофл\w*|[ах]{4,})\b",
    r"(.)\1{2,}",
    r"[!?]",
    r"[^\w\s.,!?-]",
)


def residual(*, texts: list, matrix: np.ndarray) -> np.ndarray:
    features = np.array(
        [
            [np.log1p(len(re.findall(p, text.casefold()))) for p in STYLE]
            + [sum(c.isupper() for c in text) / max(len(text), 1)]
            for text in texts
        ]
    )
    features -= features.mean(axis=0)
    features /= np.maximum(features.std(axis=0), 0.1)
    centered = matrix - matrix.mean(axis=0)
    gram = features.T @ features
    coefficients = np.linalg.solve(
        gram + np.eye(len(gram)) * len(texts) * 0.25,
        features.T @ centered,
    )

    return normalize(matrix - features @ coefficients)


def fragments(*, data: list, matrix: np.ndarray) -> list:
    """Only join the same author's earlier turns in the same channel."""
    recent = defaultdict(list)
    parts = []

    for i, turn in enumerate(data):
        msg = turn[0][0]
        prior = recent[msg.channel]
        targets = {m.parent for m, _ in turn if m.parent is not None}
        candidates = []

        for j in reversed(prior[-6:]):
            if msg.time - data[j][-1][0].time > 120:
                break

            explicit = any(m.key in targets for m, _ in data[j])
            if not explicit and (targets or msg.kind == 19):
                continue

            similarity = float(matrix[i] @ matrix[j])
            if explicit or similarity >= 0.55:
                candidates.append((explicit, similarity, j))

        parts.append(
            [i] + [j for _, _, j in sorted(candidates, reverse=True)[:2]]
        )
        prior.append(i)

    return parts


def blend(*, matrix: np.ndarray, parts: list) -> np.ndarray:
    return normalize(
        np.stack(
            [
                0.5 * (matrix[row[0]] + matrix[row[1:]].mean(axis=0))
                if len(row) > 1
                else matrix[row[0]]
                for row in parts
            ]
        )
    )


def anchors(*, texts: list, matrix: np.ndarray) -> np.ndarray:
    """Require one recurring word stem for every member of a small group."""
    buckets = defaultdict(set)

    for i, text in enumerate(texts):
        for word in re.findall(r"[^\W\d_]{5,}", text.casefold()):
            if not any(re.search(p, word) for p in STYLE):
                buckets[word[:5]].add(i)

    labels = np.arange(len(texts))
    edges = []

    for stem, members in buckets.items():
        if 3 <= len(members) <= 6:
            ix = sorted(members)
            sim = matrix[ix] @ matrix[ix].T
            edges.append(
                (float(sim[np.triu_indices(len(ix), 1)].mean()), stem, ix)
            )

    for _, _, ix in sorted(edges, reverse=True):
        if all(labels[i] == i for i in ix):
            labels[ix] = len(texts) + ix[0]

    return labels


def experiment(*, group: list, vectors: np.ndarray) -> tuple:
    texts = inputs(data=group)
    clean = residual(texts=texts, matrix=vectors)
    parts = fragments(data=group, matrix=vectors)
    joined = blend(matrix=clean, parts=parts)
    variants = {
        "style": clean,
        "fragment": blend(matrix=vectors, parts=parts),
        "both": joined,
    }
    labels = {
        name: compact.partition(data=group, matrix=matrix)
        for name, matrix in variants.items()
    }
    labels["anchor"] = anchors(texts=texts, matrix=joined)

    return labels, parts
