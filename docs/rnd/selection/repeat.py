"""Look for a fourth example outside the candidate sample."""

import argparse
import json
from pathlib import Path

import bench
import numpy as np
from assess import policies, summarize
from sample import inputs, sample
from scoring import cohorts
from signals import candidates
from study import digest, eligible, read_labels
from topics import evidence


def support(
    *, group: list, other: list, matrix: np.ndarray, batch: list
) -> list:
    data = group + other
    texts = inputs(data=data)
    stamps = np.array([t[0][0].time for t in data])
    mask = eligible(texts=texts, stamps=stamps)
    mask &= np.abs(stamps[:, None] - stamps[None, :]) >= 7 * 86400
    _, scores = evidence(texts=texts, matrix=matrix)
    selected = []

    for row in batch:
        edges = np.array(row.indices)
        valid = mask[edges, len(group) :].all(axis=0)
        if not valid.any():
            continue

        weakest = scores[edges, len(group) :].min(axis=0)
        index = int(np.argmax(np.where(valid, weakest, -np.inf)))

        if weakest[index] >= 0.12:
            selected.append((row, texts[len(group) + index]))

    return selected


def run() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--review", action="store_true")
    args = parser.parse_args()
    primary = sample(offset=80)
    external = sample(offset=60)
    vectors = bench.embeddings(
        texts=inputs(data=primary),
        cache=args.cache / "80.npz" if args.cache else None,
    )
    others = bench.embeddings(
        texts=inputs(data=external),
        cache=args.cache / "60.npz" if args.cache else None,
    )
    batches = []
    matches = []
    sizes = []

    for ix in cohorts(data=primary):
        group = [primary[i] for i in ix]
        extra = [
            i
            for i, t in enumerate(external)
            if t[0][0].author == group[0][0][0].author
        ]
        sizes.append(len(extra))
        batch = candidates(group=group, matrix=vectors[ix])
        batches.append(batch)
        matches.append(
            support(
                group=group,
                other=[external[i] for i in extra],
                matrix=np.vstack((vectors[ix], others[extra])),
                batch=batch,
            )
        )

    sequence = sorted(
        {r.row for batch in batches for r in batch},
        key=lambda row: digest(value=row),
    )
    grades = read_labels(
        path=Path(__file__).with_name("control.txt"), sequence=sequence
    )
    rows = sorted(
        {
            (*r.row, t)
            for batch in matches
            for r, t in batch
            if grades[r.row] == "3"
        },
        key=lambda row: digest(value=row),
    )

    if args.review:
        print(digest(value=rows))
        for i, row in enumerate(rows, 1):
            print(i, " | ".join(" ".join(t.split())[:100] for t in row))

        return

    marks = read_labels(
        path=Path(__file__).with_name("repeat.txt"), sequence=rows
    )
    if not set(marks.values()) <= set("0?4"):
        raise ValueError("Invalid grade")

    report = {"extra_sizes": sizes}
    for method in ("all", "combined"):
        kept = []
        verified = []
        for batch, found in zip(batches, matches, strict=True):
            pool = policies(rows=batch)[method]
            accepted = [r for r, t in found if r in pool]
            kept.append(accepted)
            verified.append(
                sum(
                    marks.get((*r.row, t)) == "4" for r, t in found if r in pool
                )
            )

        stats = summarize(batches=kept, grades=grades)["all"]
        stats.pop("baseline_full")
        report[method] = stats | {
            "confirmed": sum(verified),
            "confirmed_authors": sum(bool(v) for v in verified),
        }

    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    run()
