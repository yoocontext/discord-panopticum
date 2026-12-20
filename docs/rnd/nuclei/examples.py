"""Rank up to five seed pairs per cohort and reuse existing grades."""

from collections import Counter
from pathlib import Path

from review import blinded
from study import digest, read_labels


def assess(
    *,
    examples: list,
    known: dict,
    filename: str,
    slots: int,
    show: bool,
) -> dict:
    sequence = [pair for pair in blinded(cases=examples) if pair not in known]

    if show:
        print(digest(value=sequence))
        for i, (a, b) in enumerate(sequence, 1):
            print(i, " ".join(a.split())[:110], "|", " ".join(b.split())[:110])
        return {}

    grades = read_labels(
        path=Path(__file__).with_name("extra_" + filename), sequence=sequence
    )
    if not set(grades.values()) <= set("+~?0"):
        raise ValueError("Invalid pair labels")

    scores = known | grades
    report = {"new": len(sequence)}

    selected = {}
    for method in ("seed", "affinity"):
        selected[method] = {(a, d[method]) for a, d in examples if method in d}
        results = Counter(
            scores[a, d[method]] for a, d in examples if method in d
        )
        report[method] = {
            "labels": results,
            "missing": slots - sum(results.values()),
        }

    report["shared_unique"] = len(selected["seed"] & selected["affinity"])
    return report
