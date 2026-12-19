"""Evaluate pair separation and exact A-B-A returns independently."""

import argparse
import json
from collections import Counter
from itertools import combinations
from pathlib import Path

from branches import (
    active,
    graph,
    sparse,
)
from dataset import (
    fingerprint,
    load,
    verify,
)
from grouping import (
    components,
    measure_pair,
)


def candidates(
    *,
    group: list,
) -> dict:
    assignments = {
        mode: components(
            messages=group,
            method=mode,
        )
        for mode in ("gap60", "bridge60", "turn30")
    }

    for timeout in (30, 60, 120):
        for name, lexical in (("active", False), ("words", True)):
            assignments[f"{name}{timeout}"] = active(
                group=group,
                timeout=timeout,
                lexical=lexical,
            )

        assignments[f"graph{timeout}"] = graph(
            group=group,
            timeout=timeout,
        )

    for name, lexical in (("sparse", False), ("sparse_words", True)):
        assignments[name] = sparse(
            group=group,
            lexical=lexical,
        )

    return assignments


def returns(
    *,
    truth: str | list,
) -> list:
    labeled = [i for i, t in enumerate(truth) if t != "?"]
    last = {}
    result = []

    for j in labeled:
        i = last.get(truth[j])
        last[truth[j]] = j

        if i is None:
            continue

        middle = [k for k in labeled if i < k < j]

        if middle:
            result.append((i, middle, j))

    return result


def update(
    *,
    counts: Counter,
    truth: str,
    ids: list,
    events: list,
) -> None:
    for i, j in combinations(range(len(ids)), 2):
        if "?" not in (truth[i], truth[j]):
            measure_pair(
                scores=counts,
                actual=truth[i] == truth[j],
                linked=ids[i] == ids[j],
            )

    masked = [v if t != "?" else "?" for v, t in zip(ids, truth, strict=True)]
    counts["predicted"] += len(returns(truth=masked))

    counts["windows"] += 1
    counts["returns"] += len(events)

    for i, middle, j in events:
        joined = ids[i] == ids[j]
        counts["joined"] += joined
        counts["clean"] += joined and all(ids[i] != ids[k] for k in middle)


def summarize(
    *,
    counts: Counter,
) -> dict:
    tp, tn = counts["tp"], counts["tn"]
    errors = counts["fp"] + counts["fn"]
    macro = tp / max(1, 2 * tp + errors) + tn / max(1, 2 * tn + errors)

    return {
        **counts,
        "macro_f1": round(macro, 5),
        "return_f1": round(
            2
            * counts["clean"]
            / max(1, counts["returns"] + counts["predicted"]),
            5,
        ),
    }


def evaluate(
    *,
    labels: dict,
    pool: dict,
) -> dict:
    totals = {"all": {}, "interleaved": {}}

    for key, label in labels.items():
        if key not in pool:
            continue

        assignments = candidates(group=pool[key])
        truth = label["groups"]
        events = returns(truth=truth)

        for scope in ("all", "interleaved") if events else ("all",):
            for name, ids in assignments.items():
                update(
                    counts=totals[scope].setdefault(name, Counter()),
                    truth=truth,
                    ids=ids,
                    events=events,
                )

    return {
        scope: {k: summarize(counts=c) for k, c in table.items()}
        for scope, table in totals.items()
    }


def run(
    *,
    old: Path,
    new: Path,
) -> dict:
    benchmark = Path(__file__).resolve().parents[1] / "benchmark"
    reference = json.loads((benchmark / "results.json").read_text())
    verify(
        file=benchmark / "labels.tsv",
        expected=reference["inputs"]["labels.tsv"],
    )
    pools, labels, _ = load(
        old=old,
        new=new,
    )
    report = {}

    for split in ("dev", "test"):
        if fingerprint(pool=pools[split]) != reference[split]["fingerprint"]:
            raise ValueError("Pool drift")

        scores = evaluate(
            labels=labels,
            pool=pools[split],
        )
        report[split] = scores

        for baseline in ("gap60", "bridge60", "turn30"):
            expected = reference[split]["groups"][baseline]["macro_f1"]

            if scores["all"][baseline]["macro_f1"] != expected:
                raise ValueError("Baseline drift")

        if split == "dev":
            report["selected"] = {
                s: max(table, key=lambda k: table[k]["macro_f1"])
                for s, table in scores.items()
            }

    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    downloads = Path.home() / "Downloads"
    cli.add_argument("--old", type=Path, default=downloads / "dump.backup")
    cli.add_argument(
        "--new", type=Path, default=downloads / "open-influence-sldr.backup"
    )
    print(json.dumps(run(**vars(cli.parse_args())), indent=2))
