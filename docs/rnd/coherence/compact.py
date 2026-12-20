"""Complete linkage in author-centered cosine space."""

import re

import numpy as np
from scipy.cluster.hierarchy import (
    fcluster,
    linkage,
)
from scipy.spatial.distance import pdist


def informative(*, turn: list) -> bool:
    text = " ".join(part for _, part in turn).casefold()
    words = set(re.findall(r"[^\W_]+", re.sub(r"https?://\S+", "", text)))

    return len(words) >= 3 and any(len(word) >= 4 for word in words)


def partition(
    *,
    data: list,
    matrix: np.ndarray,
) -> np.ndarray:
    labels = np.arange(len(data))
    indices = np.flatnonzero([informative(turn=t) for t in data])

    if len(indices) < 2:
        return labels

    # subtract the author's common direction before comparing individual turns
    vectors = matrix[indices].astype(np.float64)
    vectors -= vectors.mean(axis=0)
    usable = np.linalg.norm(vectors, axis=1) > 1e-10
    indices = indices[usable]

    if len(indices) < 2:
        return labels

    distances = pdist(vectors[usable], metric="cosine").round(12)
    diameter = min(0.92, float(np.quantile(distances, 0.05)))
    tree = linkage(distances, method="complete")
    groups = fcluster(tree, t=diameter, criterion="distance")
    labels[indices] = len(data) + groups

    return labels
