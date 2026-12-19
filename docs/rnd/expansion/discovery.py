"""Find three independent exemplars per group and expand without chaining."""

import re
from itertools import combinations

import numpy as np
from sklearn.cluster import (
    HDBSCAN,
    AgglomerativeClustering,
)
from topics import terms


def exemplars(
    *,
    group: list,
    scores: np.ndarray,
    stamps: np.ndarray,
    weights: np.ndarray,
) -> tuple:
    local = scores[np.ix_(group, group)]
    central = np.mean(local, axis=1)
    chosen = []

    for pos in np.argsort(-central, kind="stable"):
        i = group[pos]

        if weights[i] < 0.35:
            continue

        if all(abs(stamps[i] - stamps[j]) >= 86400 for j in chosen):
            chosen.append(i)

        if len(chosen) == 3:
            return tuple(sorted(chosen))

    return ()


def discover(
    *,
    limit: int | None = 6,
    scores: np.ndarray,
    stamps: np.ndarray,
    weights: np.ndarray,
) -> dict:
    models = {
        "density": HDBSCAN(
            metric="precomputed",
            min_cluster_size=3,
            min_samples=2,
        ),
        "average": AgglomerativeClustering(
            metric="precomputed",
            n_clusters=None,
            linkage="average",
            distance_threshold=0.75,
        ),
    }

    distance = np.clip(1 - scores, 0, 2)
    np.fill_diagonal(distance, 0)
    result = {}

    for name, model in models.items():
        labels = model.fit_predict(distance.copy())
        ranked = []

        for label in sorted(set(labels) - {-1}):
            group = np.flatnonzero(labels == label).tolist()

            if len(group) < 3:
                continue

            core = exemplars(
                group=group,
                scores=scores,
                stamps=stamps,
                weights=weights,
            )

            if core:
                weakest = min(scores[i, j] for i, j in combinations(core, 2))
                ranked.append((weakest, core))

        result[name] = [
            core for _, core in sorted(ranked, reverse=True)[:limit]
        ]

    return result


def expand(
    *,
    core: tuple,
    scores: np.ndarray,
    stamps: np.ndarray,
) -> dict:
    support = scores[list(core)]
    mean = support.mean(axis=0)
    median = np.median(support, axis=0)
    choices = []
    used = list(core)

    for i in np.argsort(-mean, kind="stable"):
        if all(abs(stamps[i] - stamps[j]) >= 86400 for j in used):
            choices.append(int(i))
            used.append(int(i))

        if len(choices) == 5:
            break

    return {
        "top": choices,
        "moderate": [i for i in choices if median[i] >= 0.25],
        "strict": [i for i in choices if median[i] >= 0.4],
    }


def filtered(
    *,
    limit: int | None = 6,
    scores: np.ndarray,
    stamps: np.ndarray,
    weights: np.ndarray,
    texts: list,
) -> dict:
    ix = [
        i
        for i, t in enumerate(texts)
        if weights[i] >= 0.65
        and len(re.findall(r"\w+", t)) >= 4
        and len(terms(text=t)) >= 2
    ]

    groups = discover(
        limit=limit,
        scores=scores[np.ix_(ix, ix)],
        stamps=stamps[ix],
        weights=weights[ix],
    )

    return {
        name + "_filtered": [tuple(ix[j] for j in core) for core in cores]
        for name, cores in groups.items()
    }
