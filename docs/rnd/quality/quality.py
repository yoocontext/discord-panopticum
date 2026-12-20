"""Rank recurring triples without access to review labels."""

import argparse
import json
import re
from collections import Counter
from itertools import combinations
from pathlib import Path

import bench
import numpy as np
from corpus_view import prepare
from discovery import filtered
from evaluation import evaluate
from sample import inputs
from sklearn.preprocessing import normalize
from study import digest
from topics import (
    evidence,
    terms,
)


def mask(*, texts: list) -> list:
    counts = Counter(w[:4] for t in texts for w in terms(text=t))
    shared = [w for w in counts if counts[w] >= 2]

    if not shared:
        return texts

    key = max(shared, key=lambda w: (counts[w], len(w), w))
    pattern = (
        rf"\b{re.escape(key)}\w*" if len(key) == 4 else rf"\b{re.escape(key)}\b"
    )

    return [" ".join(re.sub(pattern, "", t, flags=re.I).split()) for t in texts]


def candidates(
    *,
    panel: list,
    matrix: np.ndarray,
    texts: list,
    cache: Path,
) -> list:
    weights, scores = evidence(
        texts=texts,
        matrix=matrix,
    )

    groups = filtered(
        limit=None,
        scores=scores,
        stamps=np.array([t[0][0].time for t in panel]),
        weights=weights,
        texts=texts,
    )

    cores = groups["density_filtered"]

    if not cores:
        return []

    originals = [[texts[i] for i in core] for core in cores]
    edited = [mask(texts=row) for row in originals]

    masked = bench.embeddings(
        texts=sum(edited, []),
        cache=cache,
    )

    center = matrix.mean(axis=0)
    semantic = normalize(matrix - center)
    residual = normalize(masked - center).reshape(len(cores), 3, -1)
    rows = []

    for k, core in enumerate(cores):
        base = min(scores[i, j] for i, j in combinations(core, 2))
        words = [terms(text=t) for t in originals[k]]
        overlap = max(
            len(x & y) / len(x | y) for x, y in combinations(words, 2)
        )
        local = semantic[list(core)] @ semantic.T
        background = np.delete(local, core, axis=1)
        weakest = min(local[i, core[j]] for i, j in combinations(range(3), 2))
        gap = weakest - np.quantile(background, 0.95)
        retained = min(
            residual[k, i] @ residual[k, j]
            for i, j in combinations(range(3), 2)
        )

        if any(not terms(text=t) for t in edited[k]):
            retained = -1

        ranks = {
            "baseline": base,
            "diversity": base * (1 - overlap),
            "specificity": gap,
            "masked": retained,
        }

        rows.append((core, ranks))

    return rows


def review_set(
    *,
    panels: list,
    vectors: list,
    texts: list,
    cache: Path,
) -> tuple:
    groups = [
        candidates(
            panel=p,
            matrix=vectors[a],
            texts=texts[a],
            cache=cache / f"mask{a}.npz",
        )
        for a, p in enumerate(panels)
    ]
    selected = set()

    for a, group in enumerate(groups):
        for method in ("baseline", "diversity", "specificity", "masked"):
            ranking = sorted(group, key=lambda row: -row[1][method])
            selected.update((a, core) for core, _ in ranking[:6])

    keys = list(selected)
    keys.sort(key=lambda x: digest(value=x))
    signature = digest(value=(texts, keys))

    return groups, keys, signature


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--review", action="store_true")
    args = parser.parse_args()

    data, panels, vectors = prepare(
        cache=args.cache / "full.npz",
        start=3,
        count=6,
    )

    texts = [inputs(data=p) for p in panels]
    groups, keys, signature = review_set(
        panels=panels,
        vectors=vectors,
        texts=texts,
        cache=args.cache,
    )

    if args.review:
        print(signature)

        for n, (a, core) in enumerate(keys):
            print(
                n, " | ".join(" ".join(texts[a][i].split())[:90] for i in core)
            )

        return

    report = evaluate(
        groups=groups,
        keys=keys,
        signature=signature,
    )

    report["raw"] = list(map(len, data))
    report["deduplicated"] = list(map(len, panels))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
