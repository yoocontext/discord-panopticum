"""Audit abstention against the same number of examples per author."""

import argparse
import json
from collections import Counter
from operator import attrgetter
from pathlib import Path

import bench
from sample import inputs, sample
from scoring import cohorts
from signals import candidates
from study import digest, read_labels


def policies(*, rows: list) -> dict:
    return {
        "all": rows,
        "weight": [r for r in rows if r.weight >= 0.65],
        "week": [r for r in rows if r.gap >= 7],
        "confidence": [r for r in rows if r.confidence >= 0.15],
        "combined": [
            r
            for r in rows
            if r.weight >= 0.65 and r.gap >= 7 and r.confidence >= 0.15
        ],
        **{
            f"top3_{key}": sorted(rows, key=attrgetter(key), reverse=True)[:3]
            for key in ("strength", "gap", "weight", "confidence")
        },
    }


def summarize(*, batches: list, grades: dict) -> dict:
    methods = [policies(rows=batch) for batch in batches]
    report = {}

    for name in methods[0]:
        counts = Counter()
        baseline = 0
        authors = 0
        hits = 0

        for batch, choices in zip(batches, methods, strict=True):
            rows = choices[name]
            marks = [grades[r.row] for r in rows]
            counts.update(marks)
            authors += bool(rows)
            hits += "3" in marks
            baseline += sum(grades[r.row] == "3" for r in batch[: len(rows)])

        report[name] = {
            "selected": counts.total(),
            "grades": counts,
            "authors": authors,
            "authors_with_full": hits,
            "baseline_full": baseline,
        }

    return report


def run() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--control", action="store_true")
    parser.add_argument("--review", action="store_true")
    args = parser.parse_args()
    data = sample(offset=80 if args.control else 60)
    matrix = bench.embeddings(texts=inputs(data=data), cache=args.cache)
    indices = cohorts(data=data)
    batches = [
        candidates(group=[data[i] for i in ix], matrix=matrix[ix])
        for ix in indices
    ]
    sequence = sorted(
        {r.row for batch in batches for r in batch},
        key=lambda row: digest(value=row),
    )

    if args.review:
        print(digest(value=sequence))
        for i, row in enumerate(sequence, 1):
            print(i, " | ".join(" ".join(t.split())[:100] for t in row))

        return

    filename = "control.txt" if args.control else "labels.txt"
    grades = read_labels(
        path=Path(__file__).with_name(filename), sequence=sequence
    )
    if not set(grades.values()) <= set("023?"):
        raise ValueError("Invalid grade")

    result = {
        "turns": len(data),
        "sizes": list(map(len, indices)),
        "unique": len(sequence),
        "methods": summarize(batches=batches, grades=grades),
    }

    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    run()
