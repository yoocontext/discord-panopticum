import argparse
import json
from pathlib import Path

import numpy as np
from corpus_view import prepare
from evaluation import tally
from quality import review_set
from ranking import (
    clean_vectors,
    rank,
    select,
)
from sample import inputs
from study import digest
from verify import verify


def read(
    *,
    path: Path,
    keys: list,
    signature: str,
) -> dict:
    header, *labels = path.read_text().splitlines()

    if header != signature or set(labels) - set("TRNIX"):
        raise ValueError("Check corpus and labels")

    return dict(zip(keys, labels, strict=True))


def summarize(
    *,
    selections: list,
    grades: dict,
) -> dict:
    report = {}

    for method in selections[0]:
        rows = [
            [grades[a, core] for core in panel[method]]
            for a, panel in enumerate(selections)
        ]
        report[method] = {
            "total": tally(grades=sum(rows, [])),
            "shown": list(map(len, rows)),
            "topics": [r.count("T") for r in rows],
        }

    return report


def main() -> None:
    verify()

    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--review", action="store_true")
    args = parser.parse_args()

    _, panels, vectors = prepare(
        cache=args.cache / "full.npz", start=3, count=6
    )

    texts = [inputs(data=p) for p in panels]
    clean, updated, changed = clean_vectors(
        texts=texts, vectors=vectors, cache=args.cache
    )

    _, keys, signature = review_set(
        panels=panels, vectors=vectors, texts=texts, cache=args.cache
    )

    grades = read(
        path=Path("../quality/labels.txt"), keys=keys, signature=signature
    )
    selections = []

    for a, panel in enumerate(panels):
        stamps = np.array([t[0][0].time for t in panel])
        original = rank(texts=texts[a], matrix=vectors[a], stamps=stamps)
        cleaned = rank(texts=clean[a], matrix=updated[a], stamps=stamps)
        selections.append(select(original=original, cleaned=cleaned))

    shown = {
        (a, c)
        for a, p in enumerate(selections)
        for group in p.values()
        for c in group
    }
    extra = sorted(shown - grades.keys(), key=lambda x: digest(value=x))
    header = digest(value=(signature, extra))

    if args.review:
        print(header)

        for n, (a, core) in enumerate(extra):
            print(
                n, " | ".join(" ".join(texts[a][i].split())[:90] for i in core)
            )

        return

    grades.update(read(path=Path("labels.txt"), keys=extra, signature=header))

    report = {
        "changed": changed,
        "reviewed": len(shown),
        "new": len(extra),
        "methods": summarize(selections=selections, grades=grades),
    }

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
