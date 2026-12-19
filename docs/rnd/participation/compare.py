"""Compare five views of identical discussion episodes."""

import argparse
import json
from collections import (
    Counter,
    defaultdict,
)
from pathlib import Path

import numpy as np
from evaluate import triples
from sklearn.preprocessing import normalize
from study import (
    digest,
    eligible,
    read_labels,
)
from topics import evidence
from units import prepare


def allowed_pairs(
    *,
    panel: list,
) -> np.ndarray:
    anchors = [u.anchor for u in panel]
    start = np.array([u.start for u in panel])
    end = np.array([u.end for u in panel])

    mask = eligible(
        texts=anchors,
        stamps=start,
    )

    apart = start[:, None] - end[None, :] >= 86400

    return mask & (apart | apart.T)


def proposals(
    *,
    panel: list,
    lookup: dict,
    mask: np.ndarray,
) -> dict:
    anchors = [u.anchor for u in panel]
    own = [u.own for u in panel]
    discussion = [u.discussion for u in panel]
    shared = np.stack([lookup[t] for t in discussion])
    personal = np.stack([lookup[t] for t in own])

    methods = {
        "anchor": (anchors, np.stack([lookup[t] for t in anchors])),
        "context": (anchors, np.stack([lookup[u.context] for u in panel])),
        "discussion": (discussion, shared),
        "participation": (own, normalize(0.75 * personal + 0.25 * shared)),
        "own": (own, personal),
    }

    result = {}

    for name, (texts, matrix) in methods.items():
        _, scores = evidence(
            texts=texts,
            matrix=matrix,
        )

        result[name] = triples(
            texts=[(u.own, u.others) for u in panel],
            mask=mask,
            scores=scores,
            limit=4,
        )

    return result


def summarize(
    *,
    batches: dict,
    grades: dict,
) -> dict:
    report = {}

    for name, groups in batches.items():
        marks = Counter(grades[row] for group in groups for row in group)

        report[name] = {
            "shown": marks.total(),
            "own_full": marks["3"],
            "with_context": marks["3"] + marks["E"],
            "grades": marks,
            "own_by_author": [
                sum(grades[r] == "3" for r in group) for group in groups
            ],
            "shared_anchor": sum(
                len(set(a) & set(b))
                for a, b in zip(groups, batches["anchor"], strict=True)
            ),
        }

    return report


def run() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--control", action="store_true")
    parser.add_argument("--review", action="store_true")
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()

    panels, lookup, counts = prepare(
        offset=160 if args.control else 140,
        cache=args.cache,
    )

    batches = defaultdict(list)

    counts["eligible"] = []

    for panel in panels:
        mask = allowed_pairs(panel=panel)
        counts["eligible"].append(int(mask.any(axis=1).sum()))

        methods = proposals(
            mask=mask,
            panel=panel,
            lookup=lookup,
        )

        for name, rows in methods.items():
            batches[name].append(rows)

    unique = {
        row for groups in batches.values() for group in groups for row in group
    }
    sequence = sorted(unique, key=lambda row: digest(value=row))

    if args.review:
        print(digest(value=sequence))

        for i, row in enumerate(sequence, 1):
            print(
                i,
                " | ".join(
                    " ".join(a.split())[:68] + " <- " + " ".join(b.split())[:48]
                    for a, b in row
                ),
            )

        return

    filename = "control.txt" if args.control else "labels.txt"

    grades = read_labels(
        path=Path(__file__).with_name(filename),
        sequence=sequence,
    )

    if not set(grades.values()) <= set("023E?"):
        raise ValueError("Invalid grade")

    report = {
        "counts": counts,
        "unique": len(sequence),
        "methods": summarize(
            batches=batches,
            grades=grades,
        ),
    }

    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    run()
