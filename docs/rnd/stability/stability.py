import argparse
import json
from pathlib import Path

import numpy as np
from checks import verify
from measures import (
    choose,
    evaluate_author,
)
from signals import (
    dataset,
    read,
    summarize,
)
from study import digest


def benchmark(*, cache: Path, review: bool = False) -> tuple | None:
    data = dataset(cache=cache)
    grades = data.grades

    grades.update(
        read(
            path=Path("../signals/labels.txt"),
            keys=data.extra,
            signature=data.header,
        )
    )

    authors = []
    selections = []
    thresholds = []
    sizes = []
    substitutes = []

    for a, panel in enumerate(data.panels):
        rows, threshold = evaluate_author(
            author=a,
            texts=data.clean[a],
            matrix=data.vectors[a],
            stamps=np.array([t[0][0].time for t in panel]),
            cache=cache,
        )

        authors.append(rows)

        methods = choose(rows=rows, threshold=threshold)
        assert methods["fixed"] == data.selections[a]["names_0.25"]
        assert methods["base"] == data.selections[a]["names"]
        substitutes.extend(
            (a, c, rows[c]["other"])
            for c in methods["replacement"]
            if rows[c]["other"] is not None
        )
        selections.append(methods)
        thresholds.append(round(threshold, 5))
        sizes.append(len(rows))

    shown = {
        (a, c)
        for a, p in enumerate(selections)
        for group in p.values()
        for c in group
    }
    extra = sorted(shown - grades.keys(), key=lambda x: digest(value=x))
    substitutes.sort(key=lambda x: digest(value=x))
    signature = digest(value=(data.header, extra, substitutes))

    if review:
        print(signature)

        for n, (a, core) in enumerate(extra):
            print(
                n,
                " | ".join(
                    " ".join(data.texts[a][i].split())[:90] for i in core
                ),
            )

        for n, (a, core, other) in enumerate(substitutes):
            print(
                "S",
                n,
                " | ".join(
                    " ".join(data.texts[a][i].split())[:65] for i in core
                ),
                ">",
                " ".join(data.texts[a][other].split())[:75],
            )

        return None

    grades.update(
        read(
            path=Path(__file__).with_name("labels.txt"),
            keys=extra,
            signature=signature,
        )
    )

    checks = (
        Path(__file__).with_name("substitutes.txt").read_text().splitlines()
    )
    reviewed = list(zip(substitutes, checks, strict=True))
    assert set(checks) <= {"0", "1"}
    assert all(
        mark == "0" or grades[a, c] == "T" for (a, c, _), mark in reviewed
    )

    report = {
        "substitutes": {
            "available": len(reviewed),
            "thematic": sum(grades[a, c] == "T" for a, c, _ in substitutes),
            "confirmed": checks.count("1"),
        },
        "available": sizes,
        "thresholds": thresholds,
        "reviewed": len(shown),
        "new": len(extra),
        "methods": summarize(selections=selections, grades=grades),
    }

    return report, authors, grades


def main() -> None:
    verify()

    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--review", action="store_true")
    args = parser.parse_args()
    result = benchmark(cache=args.cache, review=args.review)

    if result:
        report, _, _ = result

        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
