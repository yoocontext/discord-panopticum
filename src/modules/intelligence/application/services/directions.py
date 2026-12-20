import numpy as np
from numpy.typing import NDArray

from modules.intelligence.application.contracts.analytics import TopicEvidence

type Matrix = NDArray[np.float32]


def directions(
    *,
    evidence: list[TopicEvidence],
    neighbors: int,
    similarity: float,
    support: float,
) -> dict[int, int]:
    if len(evidence) < 2:
        return {}

    early = _unit(
        points=np.asarray([r.early for r in evidence], dtype=np.float32)
    )
    late = _unit(
        points=np.asarray([r.late for r in evidence], dtype=np.float32)
    )
    centers = _unit(points=early + late)
    stable = np.sum(early * late, axis=1) >= support
    edges: dict[tuple[int, int], float] = {}

    # bound the score matrix to a block of rows even for a large catalogue
    for start in range(0, len(evidence), neighbors):
        scores = centers[start : start + neighbors] @ centers.T

        for offset, row in enumerate(scores):
            i = start + offset

            if not stable[i]:
                continue

            row[i] = -1
            targets = np.flatnonzero(stable & (row >= similarity))
            targets = targets[
                np.argsort(-row[targets], kind="stable")[:neighbors]
            ]

            for index in targets:
                j = int(index)

                if min(early[i] @ centers[j], late[i] @ centers[j]) >= support:
                    edges[i, j] = float(row[j])

    groups = _complete_groups(
        edges=edges,
        size=len(evidence),
    )

    return {
        evidence[i].topic: min(evidence[j].topic for j in group)
        for i, group in enumerate(groups)
        if len(group) > 1
    }


def _unit(
    *,
    points: Matrix,
) -> Matrix:
    norms = np.linalg.norm(points, axis=1, keepdims=True)

    np.divide(points, norms, out=points, where=norms > 0)

    return points


def _complete_groups(
    *,
    edges: dict[tuple[int, int], float],
    size: int,
) -> list[set[int]]:
    groups = [{i} for i in range(size)]
    pairs = sorted(
        (-score, i, j)
        for (i, j), score in edges.items()
        if i < j and (j, i) in edges
    )

    for _, i, j in pairs:
        left, right = groups[i], groups[j]

        if left is right:
            continue

        # a bridge between two groups is insufficient
        if all(
            (a, b) in edges and (b, a) in edges for a in left for b in right
        ):
            left.update(right)

            for member in right:
                groups[member] = left

    return groups
