"""Pairwise conversation and adjacent utterance evaluation."""

import argparse
import csv
import json
from collections import (
    Counter,
    defaultdict,
)
from itertools import combinations
from pathlib import Path

from corpus import Message
from windows import samples


def measure_pair(
    *,
    scores: Counter,
    actual: bool,
    linked: bool,
) -> None:
    scores["tp"] += actual and linked
    scores["tn"] += not actual and not linked
    scores["fp"] += not actual and linked
    scores["fn"] += actual and not linked


def continues(
    *,
    previous: Message,
    current: Message,
    seconds: int,
    guard: bool,
) -> bool:
    if current.author != previous.author or not current.author:
        return False

    if guard and current.parent and current.parent != previous.parent:
        return False

    return current.time - previous.time <= seconds


def components(
    *,
    messages: list[Message],
    method: str,
) -> list[int]:
    roots = {}
    groups = []

    for k, msg in enumerate(messages):
        root = k
        previous = messages[k - 1] if k else None
        delay = msg.time - previous.time if previous else 0

        if method == "all":
            root = 0

        elif previous and method.startswith("gap"):
            if delay <= int(method[3:]):
                root = groups[-1]

        elif msg.parent in roots:
            root = roots[msg.parent]

        elif previous and not msg.parent and method.startswith("turn"):
            if continues(
                previous=previous,
                current=msg,
                seconds=int(method[4:]),
                guard=True,
            ):
                root = groups[-1]

        elif previous and not msg.parent and method.startswith("bridge"):
            if delay <= int(method[6:]):
                root = groups[-1]

        groups.append(root)
        roots[msg.key] = root

    return groups


def score_window(
    *,
    messages: list[Message],
    labels: str,
    continuations: set[int],
) -> dict[str, Counter]:
    assert len(labels) == len(messages) == 16
    results = defaultdict(Counter)

    for k in range(1, len(messages)):
        a, b = messages[k - 1 : k + 1]

        if a.author != b.author:
            assert k + 1 not in continuations
            continue

        for seconds in (5, 15, 30, 60, 120, 900):
            for guard in (True, False):
                measure_pair(
                    scores=results[f"join{seconds}_{int(guard)}"],
                    actual=k + 1 in continuations,
                    linked=continues(
                        previous=a,
                        current=b,
                        seconds=seconds,
                        guard=guard,
                    ),
                )

    for method in (
        "all",
        "gap15",
        "gap60",
        "gap120",
        "gap300",
        "reply",
        "turn15",
        "turn30",
        "turn60",
        "bridge15",
        "bridge60",
        "bridge120",
    ):
        assignment = components(
            messages=messages,
            method=method,
        )

        for i, j in combinations(range(len(labels)), 2):
            if "?" in (labels[i], labels[j]):
                continue

            measure_pair(
                scores=results[method],
                actual=labels[i] == labels[j],
                linked=assignment[i] == assignment[j],
            )

    return results


def benchmark(
    *,
    old: Path,
    new: Path,
) -> dict:
    file = Path(__file__).with_name("labels.tsv")

    with file.open() as stream:
        labels = {
            row["window"]: row for row in csv.DictReader(stream, delimiter="\t")
        }

    results = defaultdict(dict)

    for key, group in samples(
        old=old,
        new=new,
    ):
        expected = labels.pop(key)
        positions = expected["continuations"].split(",")

        scores = score_window(
            messages=group,
            labels=expected["groups"],
            continuations={int(n) for n in positions if n.isdigit()},
        )

        for tag in ("total", "fast" if key[0].isupper() else "slow"):
            for name, result in scores.items():
                results[tag].setdefault(name, Counter()).update(result)

    assert not labels

    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("old", type=Path)
    cli.add_argument("new", type=Path)
    print(json.dumps(benchmark(**vars(cli.parse_args())), indent=2))
