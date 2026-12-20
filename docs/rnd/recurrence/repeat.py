"""Frozen benchmark of recurring topics in one author's history at a time."""

import argparse
import json
import re
from pathlib import Path

import bench
import numpy as np
from methods import (
    anchored,
    clusters,
    retrieve,
    similarities,
    strongest,
)
from panels import (
    histories,
    select,
)
from sample import inputs
from study import digest
from totals import summarize


def unique(
    *,
    texts: list,
    stamps: np.ndarray,
) -> list:
    seen = {}

    for i in np.argsort(stamps, kind="stable"):
        key = " ".join(re.findall(r"\w+", texts[i].casefold()))

        if key:
            seen.setdefault(key, int(i))

    return list(seen.values())


def evaluate(
    *,
    data: list,
    matrix: np.ndarray,
    labels: dict,
) -> dict:
    texts = inputs(data=data)
    stamps = np.array([t[0][0].time for t in data])
    ix = unique(
        texts=texts,
        stamps=stamps,
    )
    clean = [texts[i] for i in ix]

    scores = similarities(
        texts=clean,
        matrix=matrix[ix],
    )

    groups = clusters(scores=scores)
    topics = {}

    for name, marked in labels.items():
        gold = {j for j, i in enumerate(ix) if i in marked}
        topics[name] = {
            "size": len(gold),
            "days": len({int(stamps[ix[j]] // 86400) for j in gold}),
            "anchored": {
                k: anchored(
                    groups=v,
                    gold=gold,
                )
                for k, v in groups.items()
            },
            "clusters": {
                k: strongest(
                    groups=v,
                    gold=gold,
                )
                for k, v in groups.items()
            },
            "retrieval": retrieve(
                gold=gold,
                stamps=stamps[ix],
                texts=clean,
                scores=scores,
            ),
        }

    return {
        "sample": len(data),
        "unique": len(ix),
        "topics": topics,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    authors = histories()
    panels = select(histories_data=authors)
    header, *rows = Path("labels.txt").read_text().splitlines()

    if header != digest(value=panels):
        raise ValueError("Panel changed")

    matrix = bench.embeddings(
        texts=inputs(data=sum(panels, [])),
        cache=args.cache,
    )

    report = []
    start = 0

    for a, data in enumerate(panels):
        labels = {}

        for row in rows:
            number, name, *marked = row.split()

            if int(number) == a:
                labels[name] = set(map(int, marked))

        result = evaluate(
            data=data,
            matrix=matrix[start : start + len(data)],
            labels=labels,
        )

        result["history"] = len(authors[a])
        report.append(result)
        start += len(data)

    result = {
        "totals": summarize(panels=report),
        "panels": report,
    }

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
