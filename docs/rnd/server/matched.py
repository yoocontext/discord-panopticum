"""Cut each author's hierarchy at the closest attainable server coverage."""

import compact
import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import pdist


def coverage(*, ids: np.ndarray, mask: np.ndarray) -> int:
    return int((mask & (ids[:, None] == ids[None, :])).any(axis=1).sum())


def partition(
    *,
    data: list,
    matrix: np.ndarray,
    mask: np.ndarray,
    target: int,
) -> np.ndarray:
    best = np.arange(len(data))
    indices = np.flatnonzero([compact.informative(turn=t) for t in data])

    if len(indices) < 2 or not target:
        return best

    vectors = matrix[indices] - matrix[indices].mean(axis=0)
    usable = np.linalg.norm(vectors, axis=1) > 1e-10
    indices = indices[usable]

    if len(indices) < 2:
        return best

    distances = pdist(vectors[usable], metric="cosine").round(12)
    tree = linkage(distances, method="complete")
    low, high = 0, len(tree) - 1
    error = target

    # coverage grows monotonically with the cut height
    while low <= high:
        mid = (low + high) // 2
        ids = np.arange(len(data))
        ids[indices] = len(data) + fcluster(
            tree, t=tree[mid, 2], criterion="distance"
        )
        count = coverage(ids=ids, mask=mask)

        if abs(count - target) < error:
            best = ids
            error = abs(count - target)

        if count < target:
            low = mid + 1
        else:
            high = mid - 1

    return best
