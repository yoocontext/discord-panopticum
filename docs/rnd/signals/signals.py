import argparse
import json
from dataclasses import dataclass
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


@dataclass(kw_only=True)
class Dataset:
    texts: list
    panels: list
    clean: list
    vectors: list
    changed: int
    grades: dict
    selections: list
    reviewed: int
    extra: list
    header: str


def dataset(*, cache: Path) -> Dataset:
    _, panels, vectors = prepare(cache=cache / "full.npz", start=3, count=6)

    texts = [inputs(data=p) for p in panels]
    clean, updated, changed = clean_vectors(
        texts=texts, vectors=vectors, cache=cache
    )

    _, keys, signature = review_set(
        panels=panels, vectors=vectors, texts=texts, cache=cache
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

    return Dataset(
        texts=texts,
        panels=panels,
        clean=clean,
        vectors=updated,
        changed=changed,
        grades=grades,
        selections=selections,
        reviewed=len(shown),
        extra=extra,
        header=header,
    )


def main() -> None:
    verify()

    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--review", action="store_true")
    args = parser.parse_args()

    data = dataset(cache=args.cache)

    if args.review:
        print(data.header)

        for n, (a, core) in enumerate(data.extra):
            print(
                n,
                " | ".join(
                    " ".join(data.texts[a][i].split())[:90] for i in core
                ),
            )

        return

    data.grades.update(
        read(path=Path("labels.txt"), keys=data.extra, signature=data.header)
    )

    report = {
        "changed": data.changed,
        "reviewed": data.reviewed,
        "new": len(data.extra),
        "methods": summarize(selections=data.selections, grades=data.grades),
    }

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
