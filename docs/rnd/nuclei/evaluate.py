"""Evaluate selective and overlapping clusters on the existing panels."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import bench
import numpy as np
from examples import assess
from frozen import membership
from review import blinded
from sample import inputs, sample
from scoring import cohorts
from study import eligible, read_labels, review
from topics import methods


def compare(*, data: list, matrix: np.ndarray, partitions: list) -> tuple:
    counts = defaultdict(Counter)
    groups = defaultdict(list)
    totals = Counter()
    examples = []
    for ix, labels in zip(cohorts(data=data), partitions, strict=True):
        group = [data[i] for i in ix]
        texts = inputs(data=group)
        stamps = np.array([t[0][0].time for t in group])
        mask = eligible(texts=texts, stamps=stamps)
        totals["eligible"] += int(mask.any(axis=1).sum())
        variants, affinity = methods(
            texts=texts, matrix=matrix[ix], mask=mask, labels=labels["compact"]
        )
        labels.update(variants)
        examples.extend(
            bench.examples(
                texts=texts,
                mask=mask,
                scores=affinity,
                name="affinity",
            )
        )

        for column in variants["seed"].T[:5]:
            a, b = np.flatnonzero(column)
            examples.append((texts[a], {"seed": texts[b]}))

        for name, assignment in variants.items():
            covered = (assignment @ assignment.T) & mask
            counts[name]["covered"] += int(covered.any(axis=1).sum())
            counts[name]["multiple"] += int((assignment.sum(axis=1) > 1).sum())
            for column in assignment.T:
                members = np.flatnonzero(column)
                if len(members) < 2 or np.ptp(stamps[members]) < 86400:
                    continue

                if len(members) == 2:
                    counts[name]["pairs_only"] += 1
                elif len(members) > 6:
                    counts[name]["larger"] += 1
                else:
                    groups[name].append(tuple(texts[i] for i in members))

    return counts, groups, totals, examples


def run() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--holdout", action="store_true")
    parser.add_argument("--review", action="store_true")
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--pairs", action="store_true")
    args = parser.parse_args()
    data = sample(offset=20 if args.holdout else 0)
    matrix = bench.embeddings(texts=inputs(data=data), cache=args.cache)
    cases, best, _, partitions = bench.collect(data=data, matrix=matrix)
    sequence = blinded(cases=best if args.holdout else cases + best)
    filename = "holdout.txt" if args.holdout else "labels.txt"
    scores = read_labels(
        path=Path(bench.__file__).with_name(filename), sequence=sequence
    )
    counts, groups, totals, examples = compare(
        data=data, matrix=matrix, partitions=partitions
    )
    if args.pairs:
        assess(
            examples=examples,
            known=scores,
            filename=filename,
            slots=len(partitions) * 5,
            show=True,
        )
        return
    result = review(
        groups=groups, show=args.review, path=Path(__file__).with_name(filename)
    )
    if args.review:
        return

    links = membership(data=data, partitions=partitions, scores=scores)
    totals["turns"] = len(data)
    totals["authors"] = len({t[0][0].author for t in data})
    totals["cohorts"] = len(partitions)
    print(
        json.dumps(
            {
                "totals": totals,
                "counts": counts,
                "pairs": {k: links[k] for k in ["total", *counts]},
                "groups": result,
                "top_pairs": assess(
                    examples=examples,
                    known=scores,
                    filename=filename,
                    slots=len(partitions) * 5,
                    show=False,
                ),
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    run()
