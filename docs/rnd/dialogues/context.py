"""Non-transitive context around a hit. Evaluate every unordered pair once."""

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
from grouping import (
    components,
    measure_pair,
)
from windows import samples


def candidates(
    *,
    messages: list[Message],
    left: int,
    right: int,
    explicit: list[int],
    turns: list[int],
) -> dict[str, bool]:
    delta = messages[right].time - messages[left].time
    distance = right - left
    core = turns[left] == turns[right]
    direct = explicit[left] == explicit[right]

    return {
        "one": distance == 1,
        "two": distance <= 2,
        "three": distance <= 3,
        "five": distance <= 5,
        "plusOne": core or (distance == 1 and delta <= 60),
        "plusTwo": core or (distance <= 2 and delta <= 60),
        "plusThree": core or (distance <= 3 and delta <= 120),
        "plusFive": core or (distance <= 5 and delta <= 120),
        "directTwo": direct or distance <= 2,
    }


def evaluate(
    *,
    old: Path,
    new: Path,
) -> dict:
    file = Path(__file__).with_name("labels.tsv")

    with file.open() as stream:
        labels = {
            row["window"]: row["groups"]
            for row in csv.DictReader(stream, delimiter="\t")
        }

    scores = defaultdict(Counter)

    for label, messages in samples(
        old=old,
        new=new,
    ):
        expected = labels[label]
        explicit = components(
            messages=messages,
            method="reply",
        )
        turns = components(
            messages=messages,
            method="turn30",
        )

        for i, j in combinations(range(len(messages)), 2):
            if "?" in (expected[i], expected[j]):
                continue

            variants = candidates(
                messages=messages,
                left=i,
                right=j,
                explicit=explicit,
                turns=turns,
            )

            for method, include in variants.items():
                measure_pair(
                    scores=scores[method],
                    actual=expected[i] == expected[j],
                    linked=include,
                )

    return scores


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("old", type=Path)
    cli.add_argument("new", type=Path)
    print(json.dumps(evaluate(**vars(cli.parse_args())), indent=2))
