"""Look for local changes in the topic of successive blocks."""

import math

import numpy as np


def cohesion(
    *,
    a: np.ndarray,
    b: np.ndarray,
) -> float:
    x = a.sum(axis=0)
    y = b.sum(axis=0)
    scale = np.linalg.norm(x) * np.linalg.norm(y)

    return float(x @ y / scale) if scale else 1.0


def cuts(
    *,
    group: list,
    matrix: np.ndarray,
    structural: bool,
) -> list:
    centered = matrix.copy()
    valid = matrix.any(axis=1)
    centered[valid] -= matrix[valid].mean(axis=0)
    scores = []

    for j in range(1, len(group)):
        before = group[j - 1]
        after = group[j]
        pause = after.time - before.time
        score = 1 - cohesion(
            a=centered[max(0, j - 3) : j],
            b=centered[j : j + 3],
        )

        if structural:
            score += 0.22 * math.log1p(pause / 30)
            score -= 0.5 * (before.author == after.author and pause <= 30)
            score -= 0.5 * (after.parent == before.key)

        scores.append(score)

    threshold = np.mean(scores) + np.std(scores)
    roots = [0]
    positions = {group[0].key: 0}

    for i, score in enumerate(scores):
        j = i + 1
        peak = max(scores[max(0, i - 2) : i + 3])
        split = score >= peak and score > threshold
        root = j if split else roots[-1]

        if structural and group[j].parent in positions:
            root = positions[group[j].parent]

        positions[group[j].key] = root
        roots.append(root)

    return roots
