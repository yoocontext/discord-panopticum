"""Measure utterances, partitions and a bounded context as distinct tasks."""

import math
from collections import Counter
from itertools import combinations

import numpy as np
from boundaries import cuts
from grouping import (
    components,
    continues,
    measure_pair,
)


def precision_recall(
    *,
    counts: Counter,
) -> dict:
    tp = counts["tp"]
    fp = counts["fp"]
    fn = counts["fn"]
    tn = counts["tn"]

    return {
        **counts,
        "macro_f1": round(
            tp / max(1, 2 * tp + fp + fn) + tn / max(1, 2 * tn + fp + fn), 5
        ),
        "precision": round(tp / max(1, tp + fp), 5),
        "recall": round(tp / max(1, tp + fn), 5),
        "f1": round(2 * tp / max(1, 2 * tp + fp + fn), 5),
    }


def utterances(
    *,
    group: list,
    joins: set,
    scores: dict,
) -> None:
    for j, (a, b) in enumerate(zip(group, group[1:]), 2):
        if a.author != b.author or not a.text or not b.text:
            continue

        for seconds, guard in [
            (30, False),
            (15, True),
            (30, True),
            (60, True),
            (120, True),
        ]:
            link = continues(
                previous=a,
                current=b,
                seconds=seconds,
                guard=guard,
            )
            name = f"join{seconds}" if guard else "unguarded"

            measure_pair(
                scores=scores.setdefault(name, Counter()),
                actual=j in joins,
                linked=link,
            )


def partitions(
    *,
    group: list,
    truth: str,
    matrix: np.ndarray,
    scores: dict,
) -> list:
    assignments = {
        mode: components(
            messages=group,
            method=mode,
        )
        for mode in (
            "all",
            "gap15",
            "gap60",
            "gap120",
            "reply",
            "turn30",
            "bridge60",
        )
    }

    for name, structure in (("tiling", False), ("tiling_plus", True)):
        assignments[name] = cuts(
            group=group,
            matrix=matrix,
            structural=structure,
        )

    for i, j in combinations(range(len(group)), 2):
        if "?" in (truth[i], truth[j]):
            continue

        for name, ids in assignments.items():
            measure_pair(
                scores=scores.setdefault(name, Counter()),
                actual=truth[i] == truth[j],
                linked=ids[i] == ids[j],
            )

    return assignments["turn30"]


def relevance(
    *,
    group: list,
    core: list,
    similarity: np.ndarray,
    i: int,
    j: int,
) -> dict:
    a, b = group[i], group[j]
    distance = abs(i - j)
    delay = abs(a.time - b.time)
    base = -math.log(distance)
    nearby = base - 0.45 * math.log1p(delay / 30)
    thread = nearby + 2 * (core[i] == core[j])
    semantic = similarity[i, j]
    short = 0.25 if min(len(a.text), len(b.text)) < 10 else 1.0

    return {
        "nearest": base,
        "time": nearby,
        "thread": thread,
        "cosine": semantic,
        "mixed": thread + 5 * semantic,
        "adaptive": thread + short * 8 * (semantic - 0.8),
    }


def neighbors(
    *,
    group: list,
    truth: str,
    matrix: np.ndarray,
    core: list,
    scores: dict,
) -> None:
    similarity = matrix @ matrix.T

    for i, topic in enumerate(truth):
        if topic == "?":
            continue

        pairs = {
            j: relevance(
                group=group,
                core=core,
                similarity=similarity,
                i=i,
                j=j,
            )
            for j, m in enumerate(group)
            if i != j and m.text
        }

        for name in next(iter(pairs.values())):
            ranked = sorted(
                pairs, key=lambda j: (-pairs[j][name], abs(j - i), j)
            )

            counts = scores.setdefault(name, Counter())
            counts["anchors"] += 1
            counts["available"] += min(4, truth.count(topic) - 1)

            for j in ranked[:4]:
                counts["correct"] += truth[j] == topic
                counts["unknown"] += truth[j] == "?"
                counts["slots"] += 1


def window(
    *,
    group: list,
    label: dict,
    matrix: np.ndarray,
) -> dict:
    truth = label["groups"]
    joins = {}
    groups = {}
    context = {}

    utterances(
        group=group,
        joins=label["joins"],
        scores=joins,
    )
    core = partitions(
        group=group,
        truth=truth,
        matrix=matrix,
        scores=groups,
    )
    neighbors(
        group=group,
        truth=truth,
        matrix=matrix,
        core=core,
        scores=context,
    )

    return {"joins": joins, "groups": groups, "context": context}


def aggregate(
    *,
    rows: list,
) -> dict:
    result = {}

    for task in ("joins", "groups", "context"):
        totals = {}

        for row in rows:
            for name, counts in row[task].items():
                totals.setdefault(name, Counter()).update(counts)

        if task == "context":
            result[task] = {
                name: {**c, "p4": round(c["correct"] / c["slots"], 5)}
                for name, c in totals.items()
            }
        else:
            result[task] = {
                name: precision_recall(counts=c) for name, c in totals.items()
            }

    return result
