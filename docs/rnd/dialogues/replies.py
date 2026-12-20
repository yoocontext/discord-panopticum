"""Hide explicit reply targets, then measure candidate coverage and ranking."""

import argparse
import json
import math
import re
from collections import Counter
from pathlib import Path

from corpus import (
    Message,
    read_channels,
)


def vocabulary(
    *,
    messages: list[Message],
) -> list[set[str]]:
    return [
        set(re.findall(r"[а-яa-z0-9]{4,}", msg.text.lower()))
        for msg in messages
    ]


def rank(
    *,
    messages: list[Message],
    index: int,
    tokens: list[set[str]],
    counts: Counter[str],
) -> list[int]:
    weights = {
        token: math.log(len(messages) / counts[token])
        for token in tokens[index]
    }

    scores = []

    for gap in range(1, min(index, 50) + 1):
        previous = index - gap
        same = messages[index].author == messages[previous].author
        share = tokens[previous] & tokens[index]
        overlap = math.fsum(weights[word] for word in share)
        score = overlap / 5 - math.log(gap) - 2 * same
        scores.append((score, -gap))

    return [-offset for _, offset in sorted(scores, reverse=True)]


def measure(
    *,
    messages: list[Message],
    excluded: set[int],
) -> Counter[str]:
    tokens = vocabulary(messages=messages)
    counts = Counter(token for words in tokens for token in words)
    positions = {m.key: k for k, m in enumerate(messages)}
    scores = Counter()

    for index, msg in enumerate(messages):
        if msg.key in excluded or msg.parent is None:
            continue

        parent = positions.get(msg.parent)

        if parent is None or parent >= index:
            scores["unavailable"] += 1
            continue

        distance = index - parent
        scores["pairs"] += 1

        ranks = rank(
            messages=messages,
            index=index,
            tokens=tokens,
            counts=counts,
        )

        other = next(
            (
                d
                for d in range(1, len(ranks) + 1)
                if messages[index - d].author != msg.author
            ),
            None,
        )

        scores["other"] += other == distance
        scores["five_minutes"] += msg.time - messages[parent].time <= 300

        for size in (1, 5, 20, 50):
            scores[f"previous_{size}"] += distance <= size
            scores[f"rank_{size}"] += distance in ranks[:size]

    return scores


def inventory(
    *,
    messages: list[Message],
) -> dict[str, int]:
    roots = {}

    for m in messages:
        roots[m.key] = roots.get(m.parent, m.key)

    sizes = Counter(roots.values())

    return {
        "messages": len(messages),
        "groups": sum(n > 1 for n in sizes.values()),
        "in_groups": sum(n for n in sizes.values() if n > 1),
        "max_group": max(sizes.values()),
    }


def compare(
    *,
    old: Path,
    new: Path,
) -> dict:
    seen = set()
    result = {}

    for file, prefix, tag in ((old, "", "A"), (new, "ds_", "B")):
        channels = read_channels(
            archive=file,
            prefix=prefix,
        )
        ids = {m.key for group in channels for m in group}
        result[tag + "_overlap"] = len(ids & seen)

        for number, group in enumerate(channels, start=1):
            result[tag + str(number)] = {
                "inventory": inventory(messages=group),
                "all": measure(
                    messages=group,
                    excluded=set(),
                ),
            }

            if seen:
                result[tag + str(number)]["new_targets"] = measure(
                    messages=group,
                    excluded=seen,
                )

        seen.update(ids)

    result["unique"] = len(seen)

    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("old", type=Path)
    cli.add_argument("new", type=Path)
    print(json.dumps(compare(**vars(cli.parse_args())), indent=2))
