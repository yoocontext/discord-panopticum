from itertools import combinations
from pathlib import Path

import bench
import numpy as np
from discovery import filtered
from language import (
    aliases,
    patterns,
    remove_names,
)
from topics import (
    evidence,
    terms,
)


def clean_vectors(
    *,
    texts: list,
    vectors: list,
    cache: Path,
) -> tuple:
    names = aliases()
    clean = [
        [remove_names(text=t, names=names) for t in panel] for panel in texts
    ]
    changed = [
        (a, i)
        for a, p in enumerate(clean)
        for i, t in enumerate(p)
        if texts[a][i] != t
    ]
    replacements = bench.embeddings(
        texts=[clean[a][i] or " " for a, i in changed],
        cache=cache / "names.npz",
    )

    updated = [m.copy() for m in vectors]

    for (a, i), vector in zip(changed, replacements, strict=True):
        updated[a][i] = vector

    return clean, updated, len(changed)


def rank(
    *,
    texts: list,
    matrix: np.ndarray,
    stamps: np.ndarray,
) -> tuple:
    weights, scores = evidence(texts=texts, matrix=matrix)
    groups = filtered(
        limit=None,
        scores=scores,
        stamps=stamps,
        weights=weights,
        texts=texts,
    )

    phrases = patterns(texts=texts, stamps=stamps)
    words = [terms(text=t) for t in texts]
    diverse = []
    adjusted = []

    for core in groups["density_filtered"]:
        pairs = list(combinations(core, 2))
        base = min(scores[i, j] for i, j in pairs)
        overlap = max(
            len(words[i] & words[j]) / len(words[i] | words[j])
            for i, j in pairs
        )
        score = base * (1 - overlap)
        repeated = any(phrases[i] & phrases[j] for i, j in pairs)
        diverse.append((core, score))
        adjusted.append((core, score * 0.5 if repeated else score))

    return sorted(diverse, key=lambda item: -item[1]), sorted(
        adjusted, key=lambda item: -item[1]
    )


def select(
    *,
    original: tuple,
    cleaned: tuple,
) -> dict:
    methods = {
        "diversity": original[0][:6],
        "templates": original[1][:6],
        "names": cleaned[0][:6],
        "both": cleaned[1][:6],
    }

    for threshold in (0.25, 0.30, 0.35):
        methods[f"raw_{threshold}"] = [
            row for row in original[0] if row[1] >= threshold
        ]

        methods[f"names_{threshold}"] = [
            row for row in cleaned[0] if row[1] >= threshold
        ]

        methods[str(threshold)] = [
            row for row in cleaned[1] if row[1] >= threshold
        ]

    return {
        method: [core for core, _ in rows] for method, rows in methods.items()
    }
