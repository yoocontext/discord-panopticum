"""Compare geometry while keeping the lexical contribution fixed."""

import numpy as np
from scipy.spatial.distance import cdist
from sklearn.preprocessing import normalize
from topics import evidence


def cosine(*, vectors: np.ndarray) -> np.ndarray:
    unit = normalize(vectors)

    return unit @ unit.T


def csls(*, scores: np.ndarray, mask: np.ndarray) -> np.ndarray:
    nearest = np.sort(np.where(mask, scores, -np.inf))[:, -10:]
    density = np.where(np.isfinite(nearest), nearest, 0).sum(axis=1)
    density /= np.maximum(1, np.isfinite(nearest).sum(axis=1))

    return scores - (density[:, None] + density[None, :]) / 2


def variants(*, matrix: np.ndarray, texts: list, mask: np.ndarray) -> dict:
    _, hybrid = evidence(texts=texts, matrix=matrix)
    centered = matrix - matrix.mean(axis=0)
    base = cosine(vectors=centered)
    lexical = hybrid - 0.65 * base
    values = {
        "raw": cosine(vectors=matrix),
        "centered": base,
        "hybrid": hybrid,
        "csls": csls(scores=hybrid, mask=mask),
    }

    for width in (128, 256, 512):
        reduced = normalize(matrix[:, :width])
        values[f"d{width}"] = lexical + 0.65 * cosine(
            vectors=reduced - reduced.mean(axis=0)
        )

    left, scales, _ = np.linalg.svd(centered, full_matrices=False)
    coordinates = left * scales

    for count in (1, 3):
        values[f"drop{count}"] = lexical + 0.65 * cosine(
            vectors=coordinates[:, count:]
        )

    ridge = np.mean(scales**2)
    values["whiten"] = lexical + 0.65 * cosine(
        vectors=coordinates / np.sqrt(scales**2 + ridge)
    )
    unit = normalize(centered)
    distances = cdist(unit, unit, metric="cityblock")
    values["l1"] = lexical + 0.65 * (1 - distances / np.median(distances[mask]))
    values["angle"] = lexical + 0.65 * (
        1 - 2 * np.arccos(base.clip(-1, 1)) / np.pi
    )

    return values
