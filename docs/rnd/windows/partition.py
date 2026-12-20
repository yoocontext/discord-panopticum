"""Reconstruct local discussions and measure interrupted threads."""

from collections import defaultdict

import numpy as np
from sklearn.preprocessing import normalize
from units import segment


def nearby(
    *,
    data: list,
    centered: np.ndarray,
    mode: str,
    i: int,
) -> list:
    options = []

    for j in range(max(0, i - 12), i):
        gap = data[i][0][0].time - data[j][-1][0].time

        if gap > 90:
            continue

        similarity = float(centered[i] @ centered[j])
        score = similarity - gap / 300 + 0.06 * (j == i - 1)

        if mode == "recent" and j == i - 1 and gap <= 30:
            options.append((1.0, j))

        if mode == "parallel" and score >= 0.08:
            options.append((score, j))

    return options


def online(
    *,
    data: list,
    vectors: np.ndarray,
    mode: str,
) -> list:
    centered = normalize(vectors - vectors.mean(axis=0))
    groups = []
    seen = {}
    membership = {}

    for i, turn in enumerate(data):
        msg = turn[0][0]
        parent = seen.get(msg.parent)
        chosen = None

        if mode != "pause" and parent is not None:
            chosen = membership[parent]

        elif mode == "pause" and i and msg.time - data[i - 1][-1][0].time <= 60:
            chosen = membership[i - 1]

        elif (
            mode in ("recent", "parallel") and not msg.parent and msg.kind != 19
        ):
            options = nearby(
                data=data,
                centered=centered,
                mode=mode,
                i=i,
            )

            if options:
                chosen = membership[max(options)[1]]

        if chosen is None:
            chosen = []
            groups.append(chosen)

        chosen.append(i)
        membership[i] = chosen

        for item, _ in turn:
            seen[item.key] = i

    return groups


def partitions(
    *,
    data: list,
    matrix: np.ndarray,
    labels: str,
) -> dict:
    manual = defaultdict(list)

    for i, label in enumerate(labels):
        manual[label].append(i)

    result = {
        name: online(data=data, vectors=matrix, mode=name)
        for name in ("pause", "reply", "recent", "parallel")
    }
    result["previous"] = segment(data=data, vectors=matrix)
    result["manual"] = list(manual.values())

    return result


def neighbors(
    *,
    groups: list,
) -> dict:
    return {i: set(group) - {i} for group in groups for i in group}


def metrics(
    *,
    groups: list,
    gold: list,
) -> dict:
    truth = neighbors(groups=gold)
    pred = neighbors(groups=groups)
    active = [i for i in truth if truth[i]]
    interrupted = [
        (i, j)
        for i in active
        for j in [max((k for k in truth[i] if k < i), default=i)]
        if j < i - 1
    ]
    matches = sum(len(pred[i] & truth[i]) for i in truth)
    total = sum(map(len, pred.values()))
    actual = sum(map(len, truth.values()))
    local = [
        2 * len(pred[i] & truth[i]) / (len(pred[i]) + len(truth[i]))
        for i in active
    ]

    return {
        "groups": len(groups),
        "largest": max(map(len, groups)),
        "precision": round(matches / max(total, 1), 3),
        "recall": round(matches / max(actual, 1), 3),
        "f1": round(2 * matches / (total + actual), 3),
        "turn_f1": round(float(np.mean(local)), 3),
        "resumed": [
            sum(j in pred[i] for i, j in interrupted),
            len(interrupted),
        ],
    }
