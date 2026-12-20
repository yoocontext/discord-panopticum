"""Review original messages without revealing the preprocessing strategy."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from groups import propose
from prepare import prepare
from sample import inputs
from study import digest, eligible, read_labels


def collect(*, panels: list, vectors: dict) -> tuple:
    batches = defaultdict(list)
    counts = Counter()
    for group, variants in panels:
        texts = inputs(data=group)
        mask = eligible(
            texts=texts, stamps=np.array([t[0][0].time for t in group])
        )
        counts["turns"] += len(group)
        counts["split"] += sum(len(p) > 1 for p in variants["split"])
        counts["fragments"] += sum(map(len, variants["split"]))
        counts["empty"] += sum(not p[0] for p in variants["clean"])
        for name, parts in variants.items():
            proposals = propose(
                parts=parts,
                vectors=vectors,
                mask=mask,
                anchor=name in ("raw", "both"),
            )
            for mode, indices in proposals.items():
                key = name if mode == "free" else name + "_concept"
                batches[key].append(
                    [tuple(texts[p] for p in row) for row in indices]
                )

    batches["agreement"] = [
        [row for row in raw if row in cleaned]
        for raw, cleaned in zip(batches["raw"], batches["clean"], strict=True)
    ]

    return batches, counts


def summarize(*, batches: dict, grades: dict) -> dict:
    report = {}
    for name, groups in batches.items():
        marks = Counter(grades[r] for group in groups for r in group)
        baseline = sum(
            grades[r] == "3"
            for group, raw in zip(groups, batches["raw"], strict=True)
            for r in raw[: len(group)]
        )
        report[name] = {
            "shown": marks.total(),
            "grades": marks,
            "baseline_full": baseline,
            "full_by_author": [
                sum(grades[r] == "3" for r in group) for group in groups
            ],
            "shared_with_raw": sum(
                len(set(group) & set(raw))
                for group, raw in zip(groups, batches["raw"], strict=True)
            ),
        }

    return report


def run() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--control", action="store_true")
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--review", action="store_true")
    args = parser.parse_args()
    size, panels, vectors = prepare(
        offset=120 if args.control else 100, cache=args.cache
    )
    batches, counts = collect(panels=panels, vectors=vectors)
    rows = {r for method in batches.values() for group in method for r in group}
    sequence = sorted(rows, key=lambda r: digest(value=r))

    if args.review:
        print(digest(value=sequence))
        for i, row in enumerate(sequence, 1):
            print(i, " | ".join(" ".join(t.split())[:110] for t in row))

        return

    filename = "control.txt" if args.control else "labels.txt"
    grades = read_labels(
        path=Path(__file__).with_name(filename), sequence=sequence
    )
    if not set(grades.values()) <= set("023?"):
        raise ValueError("Invalid grade")

    report = {
        "sample": size,
        "unique": len(sequence),
        "inputs": counts,
        "methods": summarize(batches=batches, grades=grades),
    }
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    run()
