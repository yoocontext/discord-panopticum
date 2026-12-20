"""Select on historical labels, review new examples on disjoint blocks."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import bench
import numpy as np
from distances import variants
from review import blinded
from sample import inputs, sample
from scoring import cohorts
from sklearn.metrics import average_precision_score
from study import digest, eligible, read_labels


def panels(*, data: list, matrix: np.ndarray):
    for indices in cohorts(data=data):
        group = [data[i] for i in indices]
        texts = inputs(data=group)
        stamps = np.array([t[0][0].time for t in group])
        mask = eligible(texts=texts, stamps=stamps)

        yield (
            texts,
            mask,
            variants(matrix=matrix[indices], texts=texts, mask=mask),
        )


def select(*, data: list, matrix: np.ndarray) -> dict:
    cases, best, _, _ = bench.collect(data=data, matrix=matrix)
    labels = read_labels(
        path=Path(bench.__file__).with_name("labels.txt"),
        sequence=blinded(cases=cases + best),
    )
    known = {frozenset(pair): v for pair, v in labels.items() if v != "?"}
    results = defaultdict(list)
    counts = []

    for texts, mask, methods in panels(data=data, matrix=matrix):
        rows = {}
        for i, j in zip(*np.nonzero(np.triu(mask, 1)), strict=True):
            pair = frozenset((texts[i], texts[j]))
            if pair in known:
                rows.setdefault(pair, (i, j))

        grades = [known[pair] == "+" for pair in rows]
        counts.append([len(rows), sum(grades)])
        if not any(grades):
            continue

        for name, scores in methods.items():
            results[name].append(
                average_precision_score(
                    grades, [scores[index] for index in rows.values()]
                )
            )

    return {
        "panel": counts,
        "ap": {
            name: round(float(np.mean(values)), 5)
            for name, values in results.items()
        },
    }


def triples(
    *, texts: list, mask: np.ndarray, scores: np.ndarray, limit: int = 3
) -> list:
    # the first edge that closes a triangle maximizes its weakest link
    i, j = np.nonzero(np.triu(mask, 1))
    seen = np.zeros_like(mask)
    used = set()
    rows = []

    for index in np.argsort(-scores[i, j], kind="stable"):
        a, b = i[index], j[index]
        if a in used or b in used:
            continue

        common = np.flatnonzero(seen[a] & seen[b])
        if len(common):
            c = common[np.argmax(scores[a, common] + scores[b, common])]
            rows.append(tuple(texts[p] for p in sorted((a, b, c))))
            used.update((a, b, c))
            seen[:, [a, b, c]] = False
            if len(rows) == limit:
                break
        else:
            seen[a, b] = seen[b, a] = True

    return rows


def validate(*, data: list, matrix: np.ndarray, show: bool) -> dict:
    proposals = defaultdict(list)
    sizes = []

    for texts, mask, methods in panels(data=data, matrix=matrix):
        sizes.append(len(texts))
        for name in ("raw", "hybrid", "drop3", "d128"):
            scores = methods[name]
            pairs = bench.examples(
                texts=texts, mask=mask, scores=scores, name=name
            )
            proposals[name].append(
                [(a, d[name]) for a, d in pairs]
                + triples(texts=texts, mask=mask, scores=scores)
            )

    rows = {
        row
        for batches in proposals.values()
        for batch in batches
        for row in batch
    }
    sequence = sorted(rows, key=lambda row: digest(value=row))

    if show:
        print(digest(value=sequence))
        for i, row in enumerate(sequence, 1):
            print(i, " | ".join(" ".join(t.split())[:100] for t in row))
        return {}

    grades = read_labels(
        path=Path(__file__).with_name("labels.txt"), sequence=sequence
    )
    report = {}
    for name, batches in proposals.items():
        stats = {}
        for width in (2, 3):
            selected = [
                [grades[row] for row in batch if len(row) == width]
                for batch in batches
            ]
            counts = Counter(mark for group in selected for mark in group)
            if not set(counts) <= set("0?2" + ("3" if width == 3 else "")):
                raise ValueError("Invalid grade")

            stats[width] = {
                "grades": counts,
                "full_by_rank": [
                    rank.count(str(width))
                    for rank in zip(*selected, strict=True)
                ],
                "full_by_author": [
                    group.count(str(width)) for group in selected
                ],
            }

        report[name] = stats

    return {
        "turns": len(data),
        "cohorts": sizes,
        "unique": len(rows),
        "methods": report,
    }


def run() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--fresh", action="store_true")
    parser.add_argument("--review", action="store_true")
    args = parser.parse_args()
    data = sample(offset=40 if args.fresh else 0)
    matrix = bench.embeddings(texts=inputs(data=data), cache=args.cache)
    if args.fresh:
        result = validate(data=data, matrix=matrix, show=args.review)
    else:
        result = select(data=data, matrix=matrix)

    if result:
        print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    run()
