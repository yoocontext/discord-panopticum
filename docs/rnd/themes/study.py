"""Reproduce the fixed #14 panel and review complete groups across days."""

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import bench
import numpy as np
from frozen import membership
from review import blinded
from sample import inputs, sample
from scoring import cohorts
from variants import experiment


def digest(*, value: object) -> str:
    return hashlib.sha256(repr(value).encode()).hexdigest()


def read_labels(*, path: Path, sequence: list) -> dict:
    header, *rows = path.read_text().splitlines()

    if header != digest(value=sequence):
        raise ValueError(f"Different panel for {path.name}")

    return dict(zip(sequence, "".join(rows), strict=True))


def eligible(*, texts: list, stamps: np.ndarray) -> np.ndarray:
    words = np.array([len(re.findall(r"\w+", s)) >= 4 for s in texts])
    folded = np.array([s.casefold() for s in texts])

    return (
        words[:, None]
        & words[None, :]
        & (folded[:, None] != folded[None, :])
        & (np.abs(stamps[:, None] - stamps[None, :]) >= 86400)
    )


def measure(*, data: list, matrix: np.ndarray, partitions: list) -> tuple:
    counts = Counter()
    groups = defaultdict(list)

    for ix, labels in zip(cohorts(data=data), partitions, strict=True):
        group = [data[i] for i in ix]
        texts = inputs(data=group)
        stamps = np.array([t[0][0].time for t in group])
        extra, parts = experiment(group=group, vectors=matrix[ix])
        labels.update(extra)
        counts["joined"] += sum(len(row) > 1 for row in parts)
        counts["cohort_turns"] += len(ix)
        mask = eligible(texts=texts, stamps=stamps)
        counts["eligible"] += int(mask.any(axis=1).sum())

        for method in ("compact", "style", "fragment", "both", "anchor"):
            ids = labels[method]
            accepted = mask & (ids[:, None] == ids[None, :])
            counts[method] += int(accepted.any(axis=1).sum())

            for label, size in zip(
                *np.unique(ids, return_counts=True), strict=True
            ):
                if not 3 <= size <= 6:
                    continue

                members = np.flatnonzero(ids == label)
                if np.ptp(stamps[members]) >= 86400:
                    if method in ("fragment", "both"):
                        for i, j in combinations(members, 2):
                            counts[f"{method}_pairs"] += 1
                            if not set(parts[i]).isdisjoint(parts[j]):
                                counts[f"{method}_overlap"] += 1

                    groups[method].append(tuple(texts[i] for i in members))

    return counts, groups


def review(*, groups: dict, show: bool, path: Path) -> dict:
    chosen = {
        method: sorted(rows, key=lambda row: digest(value=row))[:12]
        for method, rows in groups.items()
    }
    sequence = sorted(
        {row for rows in chosen.values() for row in rows},
        key=lambda row: digest(value=("blind", row)),
    )

    if show:
        print(digest(value=sequence))
        for i, row in enumerate(sequence, 1):
            print(i, " | ".join(" ".join(t.split()) for t in row))
        return {}

    grades = read_labels(path=path, sequence=sequence)
    summary = {}
    for method, rows in chosen.items():
        values = Counter()
        for row in rows:
            mark = grades[row]
            if mark == "?":
                values["unclear"] += 1
                continue
            number = int(mark)
            if number == 1 or number > len(row):
                raise ValueError("Invalid group grade")
            values[
                "full"
                if number == len(row)
                else "partial"
                if number
                else "none"
            ] += 1
            values["shared_turns"] += number
            values["judged_turns"] += len(row)

        summary[method] = {
            "available": len(groups[method]),
            "reviewed": len(rows),
            **values,
        }

    return {"unique": len(sequence), "methods": summary}


def run() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--holdout", action="store_true")
    parser.add_argument("--review", action="store_true")
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    data = sample(offset=20 if args.holdout else 0)
    matrix = bench.embeddings(texts=inputs(data=data), cache=args.cache)
    cases, best, _, partitions = bench.collect(data=data, matrix=matrix)
    sequence = blinded(cases=best if args.holdout else cases + best)
    filename = "holdout.txt" if args.holdout else "labels.txt"
    scores = read_labels(
        path=Path(bench.__file__).with_name(filename), sequence=sequence
    )
    counts, groups = measure(data=data, matrix=matrix, partitions=partitions)
    result = review(
        groups=groups, show=args.review, path=Path(__file__).with_name(filename)
    )
    if args.review:
        return

    links = membership(data=data, partitions=partitions, scores=scores)
    print(
        json.dumps(
            {"counts": counts, "pairs": links, "groups": result},
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    run()
