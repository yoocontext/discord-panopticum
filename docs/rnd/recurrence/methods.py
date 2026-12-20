"""Evaluate automatic groups and retrieval from two earlier examples."""

import re

import numpy as np
from sklearn.cluster import (
    HDBSCAN,
    AgglomerativeClustering,
)
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize
from topics import evidence


def similarities(
    *,
    texts: list,
    matrix: np.ndarray,
) -> dict:
    centered = normalize(matrix - matrix.mean(axis=0))
    _, hybrid = evidence(
        texts=texts,
        matrix=matrix,
    )

    chars = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
    ).fit_transform(texts)

    return {
        "char": (chars @ chars.T).toarray(),
        "cosine": matrix @ matrix.T,
        "centered": centered @ centered.T,
        "hybrid": hybrid,
    }


def clusters(
    *,
    scores: dict,
) -> dict:
    result = {}

    for name in ("char", "centered", "hybrid"):
        distance = np.clip(1 - scores[name], 0, 2)
        np.fill_diagonal(distance, 0)

        for link in ("single", "average", "complete", "density"):
            if link == "density":
                model = HDBSCAN(
                    metric="precomputed",
                    min_cluster_size=3,
                    min_samples=2,
                )
            else:
                model = AgglomerativeClustering(
                    metric="precomputed",
                    n_clusters=None,
                    linkage=link,
                    distance_threshold=0.75,
                )

            labels = model.fit_predict(distance)
            result[f"{name}_{link}"] = [
                set(np.flatnonzero(labels == label))
                for label in sorted(set(labels) - {-1})
                if np.count_nonzero(labels == label) >= 3
            ]

    return result


def measure(
    *,
    predicted: set,
    gold: set,
) -> dict:
    hits = len(predicted & gold)

    return {
        "hits": hits,
        "extra": len(predicted - gold),
        "missed": len(gold - predicted),
        "precision": round(hits / max(1, len(predicted)), 4),
        "recall": round(hits / len(gold), 4),
        "f1": round(2 * hits / (len(predicted) + len(gold)), 4),
    }


def strongest(
    *,
    groups: list,
    gold: set,
) -> dict:
    matches = [
        measure(
            predicted=g,
            gold=gold,
        )
        for g in groups
        if g & gold
    ]

    return max(
        matches,
        key=lambda m: (m["f1"], m["precision"]),
        default=measure(
            predicted=set(),
            gold=gold,
        ),
    )


def stems(
    *,
    text: str,
) -> set:
    return {word[:4] for word in re.findall(r"[^\W_]{4,}", text.casefold())}


def retrieve(
    *,
    gold: set,
    stamps: np.ndarray,
    texts: list,
    scores: dict,
) -> dict:
    first = min(gold)
    second = next(i for i in sorted(gold) if stamps[i] - stamps[first] >= 86400)
    pool = np.flatnonzero(stamps >= stamps[second] + 86400)
    target = gold.intersection(pool)
    shared = stems(text=texts[first]) | stems(text=texts[second])
    novel = {i for i in target if shared.isdisjoint(stems(text=texts[i]))}
    rows = {}

    for name, sim in scores.items():
        means = (sim[first] + sim[second]) / 2
        order = pool[np.argsort(-means[pool], kind="stable")]
        chosen = set(order[:10])
        rows[name] = measure(
            predicted=chosen,
            gold=target,
        )
        rows[name]["novel_hits"] = len(chosen & novel)

    return {
        "pool": len(pool),
        "target": len(target),
        "novel": len(novel),
        "methods": rows,
    }


def anchored(
    *,
    groups: list,
    gold: set,
) -> dict:
    by_item = {i: group for group in groups for i in group}
    scores = []

    for i in sorted(gold):
        scores.append(
            measure(
                predicted=by_item.get(i, set()) - {i},
                gold=gold - {i},
            )
        )

    return {
        "hits": sum(row["hits"] for row in scores),
        "extra": sum(row["extra"] for row in scores),
        "missed": sum(row["missed"] for row in scores),
        "empty": sum(row["hits"] + row["extra"] == 0 for row in scores),
        "f1": round(sum(row["f1"] for row in scores) / len(scores), 4),
    }
