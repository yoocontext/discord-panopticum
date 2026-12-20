"""Blend a single earlier turn into the original vector before union Leiden."""

import numpy as np
from adaptive import (
    detect,
    graphs,
)


def contextual_vectors(
    *,
    data: list,
    matrix: np.ndarray,
) -> np.ndarray:
    previous = {}
    seen = {}
    result = matrix.copy()

    for i, turn in enumerate(data):
        first = turn[0][0]
        channel = first.channel
        targets = {msg.parent for msg, _ in turn if msg.parent is not None}
        source = None
        weight = 0.4

        if len(targets) == 1:
            source = seen.get((channel, next(iter(targets))))

        # missing replies must not inherit a nearby unrelated turn
        elif not targets and all(msg.kind != 19 for msg, _ in turn):
            last = previous.get(channel)

            if last is not None:
                pause = first.time - data[last][-1][0].time

                if 0 <= pause <= 30:
                    source = last
                    weight = 0.2

        if source is not None:
            # use raw parents to stop context propagating down a chain
            vector = (1 - weight) * matrix[i] + weight * matrix[source]
            result[i] = vector / np.linalg.norm(vector)

        previous[channel] = i

        for msg, _ in turn:
            seen[channel, msg.key] = i

    return result


def partition(
    *,
    data: list,
    matrix: np.ndarray,
    indices: list,
) -> np.ndarray:
    vectors = contextual_vectors(
        data=data,
        matrix=matrix,
    )

    return detect(
        weights=graphs(matrix=vectors[indices])["union"],
        seed=42,
    )
