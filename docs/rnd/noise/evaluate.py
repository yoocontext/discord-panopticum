"""Measure downweighting proposals. No text or vectors are exported."""

import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path

from dataset import (
    fingerprint,
    load,
)


def positions(
    *,
    field: str,
) -> set[int]:
    if field == "-":
        return set()

    return set(map(int, field.split(",")))


def annotations(
    *,
    expected: dict,
) -> dict:
    path = Path(__file__).with_name("labels.tsv")

    with path.open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))

    labels = {}

    for row in rows:
        key = row["window"]
        noise = positions(field=row["noise"])
        uncertain = positions(field=row["uncertain"])

        if noise & uncertain or not (noise | uncertain) <= set(range(1, 17)):
            raise ValueError(f"Invalid labels for {key}")

        labels[key] = noise, uncertain

    if len(labels) != len(rows) or labels.keys() != expected.keys():
        raise ValueError("Unexpected windows")

    return labels


def filters(
    *,
    text: str,
    repeated: bool,
    reply: bool,
) -> dict:
    normalized = text.casefold()
    words = re.findall(r"[^\W_]+", normalized)
    reaction = not words or bool(
        re.fullmatch(r"(?:[ахэыxah]{4,}|л+о+л+|кек+)", "".join(words))
    )
    notification = bool(re.search(r"\badvanced to level\s+\d+\b", normalized))
    obvious = reaction or notification
    combined = obvious or repeated
    aggressive = combined or len(words) <= 2
    protected = any(c.isdigit() for c in text) or reply

    return {
        "keep": False,
        "short": len(words) <= 2,
        "obvious": obvious,
        "repeat": combined,
        "guarded": obvious or (repeated and not protected),
        "aggressive": aggressive,
        "guarded_short": obvious or (aggressive and not protected),
    }


def tally(
    *,
    counts: Counter,
    noise: bool,
    flag: bool,
    short: bool,
    reply: bool,
) -> None:
    counts["noise"] += noise
    counts["useful"] += not noise
    counts["flagged_noise"] += noise and flag
    counts["flagged_useful"] += not noise and flag
    counts["short_useful"] += not noise and short
    counts["flagged_short_useful"] += not noise and flag and short
    counts["short_useful_reply"] += not noise and short and reply
    counts["flagged_short_useful_reply"] += (
        not noise and flag and short and reply
    )


def evaluate_window(
    *,
    group: list,
    noise: set,
    uncertain: set,
    methods: dict,
    excluded: Counter,
) -> None:
    seen = set()

    for i, m in enumerate(group, 1):
        if not m.text:
            if i in noise | uncertain:
                raise ValueError("Empty text cannot be labelled")

            excluded["empty"] += 1
            continue

        key = m.text.casefold()
        decisions = filters(
            text=m.text,
            repeated=key in seen,
            reply=bool(m.parent),
        )

        seen.add(key)

        if i in uncertain:
            excluded["uncertain"] += 1
            continue

        for method, flag in decisions.items():
            tally(
                counts=methods.setdefault(method, Counter()),
                noise=i in noise,
                flag=flag,
                short=decisions["short"],
                reply=bool(m.parent),
            )


def report(
    *,
    pool: dict,
    labels: dict,
) -> dict:
    methods = {}
    excluded = Counter()

    for key, group in pool.items():
        if key not in labels:
            continue

        noise, uncertain = labels[key]

        evaluate_window(
            group=group,
            noise=noise,
            uncertain=uncertain,
            methods=methods,
            excluded=excluded,
        )

    for counts in methods.values():
        hits = counts["flagged_noise"]
        errors = counts["flagged_useful"]
        counts["precision"] = (
            round(hits / (hits + errors), 4) if hits + errors else None
        )
        counts["recall"] = round(hits / counts["noise"], 4)

    return {
        "excluded": excluded,
        "methods": methods,
    }


def run(
    *,
    old: Path,
    new: Path,
) -> dict:
    pools, expected, _ = load(
        old=old,
        new=new,
    )

    reference = Path(__file__).parent.parent / "benchmark" / "results.json"
    baseline = json.loads(reference.read_text())
    labels = annotations(expected=expected)
    results = {}

    for split, pool in pools.items():
        if fingerprint(pool=pool) != baseline[split]["fingerprint"]:
            raise ValueError("Benchmark pool changed")

        results[split] = report(
            pool=pool,
            labels=labels,
        )

        if split == "dev":
            results["selected"] = max(
                results[split]["methods"],
                key=lambda method: utility(
                    counts=results[split]["methods"][method],
                ),
            )

    return results


def utility(
    *,
    counts: dict,
) -> int:
    return counts["flagged_noise"] - 5 * counts["flagged_useful"]


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    downloads = Path.home() / "Downloads"
    cli.add_argument("--old", type=Path, default=downloads / "dump.backup")
    cli.add_argument(
        "--new", type=Path, default=downloads / "open-influence-sldr.backup"
    )

    print(json.dumps(run(**vars(cli.parse_args())), indent=2))
