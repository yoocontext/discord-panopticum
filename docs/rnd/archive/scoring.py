import random
from collections import defaultdict

import numpy as np
from experiment import stability
from review import (
    clusters,
    grade,
    pairs,
    strongest,
)
from sample import inputs


def cohorts(
    *,
    data: list,
) -> list:
    members = defaultdict(list)

    for i, t in enumerate(data):
        members[t[0][0].author].append(i)

    return [ix for ix in members.values() if len(ix) >= 100]


def inspect_pairs(
    *,
    data: list,
    matrix: np.ndarray,
    best: bool = False,
) -> list:
    cases = []
    rng = random.Random(310)

    for indices in cohorts(data=data):
        group = [data[i] for i in indices]
        vectors = matrix[indices]
        if best:
            cases.extend(
                strongest(
                    matrix=vectors,
                    texts=inputs(data=group),
                    stamps=np.array([t[0][0].time for t in group]),
                )
            )
            continue

        labels = clusters(matrix=vectors)

        cases.extend(
            pairs(
                matrix=vectors,
                texts=inputs(data=group),
                stamps=np.array([t[0][0].time for t in group]),
                labels=labels,
                rng=rng,
            )
        )

    return cases


def summarize(
    *,
    matrix: np.ndarray,
) -> dict:
    from timeline import (
        fit,
        layout_quality,
    )

    split = len(matrix) * 2 // 3
    previous = matrix[:split]
    old = clusters(matrix=previous)
    new = clusters(matrix=matrix)
    metrics = {}

    for name, ids in new.items():
        counts = np.unique(ids, return_counts=True)[1]

        metrics[name] = {
            "old_ari": stability(
                old=old[name],
                new=ids,
            )["ari"],
            "isolated_fraction": float((counts == 1).sum() / len(ids)),
            "largest_fraction": float(counts.max() / len(ids)),
        }

    model = fit(matrix=previous)
    before = model.embedding_

    layouts = {
        "refit": fit(matrix=matrix).embedding_,
        "transform": np.vstack([before, model.transform(matrix[split:])]),
    }

    for name, coords in layouts.items():
        metrics[name] = layout_quality(
            matrix=matrix,
            old=before,
            new=coords,
        )

    return metrics


def evaluate(
    *,
    matrix: np.ndarray,
    data: list,
) -> dict:
    cases = inspect_pairs(
        data=data,
        matrix=matrix,
    )

    review = grade(cases=cases)
    members = cohorts(data=data)
    rows = [summarize(matrix=matrix[ix]) for ix in members]

    summary = {
        name: {
            key: round(float(np.mean([r[name][key] for r in rows])), 4)
            for key in values
        }
        for name, values in rows[0].items()
    }

    return {
        "sample_turns": len(data),
        "sample_messages": sum(map(len, data)),
        "channels": len({t[0][0].channel for t in data}),
        "cohorts": len(members),
        "cohort_turns": sum(map(len, members)),
        "pair_review": review,
        "best_pairs": grade(
            cases=inspect_pairs(
                data=data,
                matrix=matrix,
                best=True,
            ),
            file="best.txt",
        ),
        "means": summary,
    }
