import json
from itertools import combinations
from pathlib import Path

import numpy as np
from ranking import rank
from recovery import (
    recovery,
    substitute,
    trials,
)
from sklearn.preprocessing import normalize
from study import digest
from topics import evidence, terms


def support(
    *,
    core: tuple,
    scores: np.ndarray,
    stamps: np.ndarray,
    weights: np.ndarray,
) -> int:
    median = np.median(scores[list(core)], axis=0)
    used = list(core)

    for i in np.argsort(-median, kind="stable"):
        if median[i] < 0.25:
            break

        if weights[i] >= 0.65 and all(
            abs(stamps[i] - stamps[j]) >= 86400 for j in used
        ):
            used.append(i)

    return len(used) - 3


def evaluate_author(
    *,
    author: int,
    texts: list,
    matrix: np.ndarray,
    stamps: np.ndarray,
    cache: Path,
) -> tuple:
    ranked, _ = rank(
        texts=texts,
        matrix=matrix,
        stamps=stamps,
    )

    weights, scores = evidence(texts=texts, matrix=matrix)
    mask = weights >= 0.65
    valid = (np.abs(stamps[:, None] - stamps) >= 86400) & mask[:, None] & mask
    threshold = float(np.quantile(scores[valid], 0.999))
    vectors = normalize(matrix - matrix.mean(axis=0))
    semantic = vectors @ vectors.T
    signature = digest(value=(author, texts, stamps.tolist(), ranked))
    path = cache / f"trials{author}.json"

    if path.exists():
        saved = json.loads(path.read_text())

        if saved["signature"] != signature:
            raise ValueError("Incompatible recovery cache")

        counts = saved["counts"]

    else:
        draws = trials(
            texts=texts,
            matrix=matrix,
            stamps=stamps,
            author=author,
        )

        counts = [
            (
                *recovery(core=core, draws=draws),
                substitute(core=core, draws=draws),
            )
            for core, _ in ranked
        ]
        path.write_text(json.dumps({"signature": signature, "counts": counts}))

    rows = {}

    for (core, base), (n, hits, m, replacements, other) in zip(
        ranked, counts, strict=True
    ):
        extra = support(
            core=core, scores=scores, stamps=stamps, weights=weights
        )
        weakest = min(semantic[i, j] for i, j in combinations(core, 2))
        outside = np.delete(semantic[list(core)], core, axis=1)
        background = np.partition(outside, -10, axis=1)[:, -10].mean()
        words = [terms(text=texts[i]) for i in core]
        diversity = 1 - max(
            len(x & y) / len(x | y) for x, y in combinations(words, 2)
        )

        rows[core] = {
            "diversity": diversity,
            "weight": min(weights[list(core)]),
            "other": other,
            "base": base,
            "history": extra,
            "density": weakest - background,
            "intact": hits / n if n else 0,
            "replacement": replacements / m if m else 0,
        }

    return rows, threshold


def choose(
    *,
    rows: dict,
    threshold: float,
) -> dict:
    methods = {}

    for key in ("base", "history", "density", "intact", "replacement"):
        methods[key] = sorted(rows, key=lambda c: -rows[c][key])[:6]

    methods["fixed"] = [c for c, r in rows.items() if r["base"] >= 0.25]
    methods["personal"] = [c for c, r in rows.items() if r["base"] >= threshold]

    for key, floor in (
        ("history", 2),
        ("density", 0),
        ("intact", 0.75),
        ("replacement", 0.5),
    ):
        methods["fixed_" + key] = [
            c for c in methods["fixed"] if rows[c][key] >= floor
        ]

    return methods
