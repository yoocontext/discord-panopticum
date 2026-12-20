"""Compare the dev-selected recipes, retaining paired wins and losses."""

import argparse
import json
import random
from collections import Counter
from pathlib import Path

from dataset import (
    read_table,
    verify,
)


def changes(
    *,
    before: list,
    after: list,
) -> list[int]:
    return [
        int(b is not None and b <= 5) - int(a is not None and a <= 5)
        for a, b in zip(before, after, strict=True)
    ]


def interval(
    *,
    windows: list,
    deltas: list,
) -> tuple[float, float]:
    counts = Counter(windows)
    gains = Counter()

    for name, value in zip(windows, deltas, strict=True):
        gains[name] += value

    rng = random.Random(42)
    trials = []

    for _ in range(5000):
        batch = rng.choices(list(counts), k=len(counts))
        trials.append(
            100 * sum(gains[k] for k in batch) / sum(counts[k] for k in batch)
        )

    trials.sort()

    return trials[125], trials[4874]


def search_diff(
    *,
    previous: dict,
    current: dict,
    split: str,
    old: str,
    new: str,
) -> None:
    queries = [
        (i, q["window"])
        for i, q in enumerate(read_table(name="queries.tsv"), 1)
        if q["window"].startswith(split + ".")
    ]
    delta = changes(
        before=previous["ranks"][old],
        after=current["ranks"][new],
    )
    low, high = interval(
        windows=[w for _, w in queries],
        deltas=delta,
    )

    for label, value in (("Добавились", 1), ("Выпали", -1)):
        numbers = [
            str(i)
            for (i, _), d in zip(queries, delta, strict=True)
            if d == value
        ]
        print(label, " ".join(numbers) or "—")

    print(
        f"Δ Hit@5 {100 * sum(delta) / len(delta):+.1f} п.п. "
        f"95% [{low:+.1f}, {high:+.1f}]"
    )


def compare(
    *,
    reference: dict,
    current: dict,
    baseline: str | None,
) -> None:
    if reference["inputs"] != current["inputs"]:
        raise ValueError("Incompatible benchmark inputs")

    for name, expected in current["inputs"].items():
        if name not in ("labels.tsv", "queries.tsv"):
            raise ValueError("Unexpected benchmark input")

        verify(
            file=Path(__file__).with_name(name),
            expected=expected,
        )

    for split in ("dev", "test"):
        if split not in current:
            continue

        print(split)
        a, b = reference[split], current[split]

        if a["fingerprint"] != b["fingerprint"]:
            raise ValueError("Search pool changed")

        for task, metric in (
            ("search", "hit5"),
            ("joins", "f1"),
            ("groups", "macro_f1"),
            ("context", "p4"),
        ):
            old = reference["selected"][task]
            new = current["selected"][task]

            if task == "search" and baseline:
                old = baseline

            print(
                task,
                metric,
                old,
                a[task][old][metric],
                "→",
                new,
                b[task][new][metric],
            )

            if task == "search":
                search_diff(
                    previous=a,
                    current=b,
                    split=split,
                    old=old,
                    new=new,
                )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    default = Path(__file__).with_name("results.json")
    cli.add_argument("current", type=Path, nargs="?", default=default)
    cli.add_argument("--reference", type=Path, default=default)
    cli.add_argument("--baseline")
    args = cli.parse_args()

    compare(
        reference=json.loads(args.reference.read_text()),
        current=json.loads(args.current.read_text()),
        baseline=args.baseline,
    )
