"""Compare author-local partitions with slices of server-wide partitions."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import bench
import compact
import graph
import matched
import numpy as np
from frozen import membership
from review import blinded
from sample import inputs, sample
from scoring import cohorts
from study import eligible, read_labels, review


def shared(*, data: list, matrix: np.ndarray) -> dict:
    return {
        "server": compact.partition(data=data, matrix=matrix),
        "global_graph": graph.partition(
            data=data, matrix=matrix, cross_only=False
        ),
        "cross": graph.partition(data=data, matrix=matrix, cross_only=True),
    }


def compare(*, data: list, matrix: np.ndarray, partitions: list) -> tuple:
    server = shared(data=data, matrix=matrix)
    counts = defaultdict(Counter)
    groups = defaultdict(list)
    totals = Counter()
    for ix, labels in zip(cohorts(data=data), partitions, strict=True):
        group = [data[i] for i in ix]
        texts = inputs(data=group)
        stamps = np.array([t[0][0].time for t in group])
        mask = eligible(texts=texts, stamps=stamps)
        totals["eligible"] += int(mask.any(axis=1).sum())
        labels["local_graph"] = graph.partition(
            data=group, matrix=matrix[ix], cross_only=False
        )
        labels.update({name: ids[ix] for name, ids in server.items()})
        labels["matched"] = matched.partition(
            data=group,
            matrix=matrix[ix],
            mask=mask,
            target=matched.coverage(ids=labels["server"], mask=mask),
        )
        for name in ("compact", "local_graph", "matched", *server):
            ids = labels[name]
            same = ids[:, None] == ids[None, :]
            counts[name]["covered"] += int((same & mask).any(axis=1).sum())
            for label, size in zip(
                *np.unique(ids, return_counts=True), strict=True
            ):
                if size < 3:
                    continue

                members = np.flatnonzero(ids == label)
                if np.ptp(stamps[members]) < 86400:
                    continue

                if size > 6:
                    counts[name]["larger"] += 1
                    continue

                if (
                    name in server
                    and np.count_nonzero(server[name] == label) > size
                ):
                    counts[name]["with_other_authors"] += 1

                groups[name].append(tuple(texts[i] for i in members))

    return counts, groups, totals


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
    counts, groups, totals = compare(
        data=data, matrix=matrix, partitions=partitions
    )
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
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    run()
