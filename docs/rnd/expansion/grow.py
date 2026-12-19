"""Full history discovery. The earlier labels are used only for the control."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from corpus_view import prepare
from discovery import (
    discover,
    expand,
    filtered,
)
from grading import (
    annotate,
    review_order,
    summarize,
)
from reference import (
    control_counts,
    reference,
    search,
)
from sample import inputs
from topics import evidence


def propose(
    *,
    panels: list,
    texts: list,
    vectors: list,
    known: list,
) -> tuple:
    methods = defaultdict(list)
    additions = {}
    guided = {}

    for a, panel in enumerate(panels):
        stamps = np.array([t[0][0].time for t in panel])

        weights, scores = evidence(
            texts=texts[a],
            matrix=vectors[a],
        )

        groups = discover(
            scores=scores,
            stamps=stamps,
            weights=weights,
        )

        groups.update(
            filtered(
                scores=scores,
                stamps=stamps,
                weights=weights,
                texts=texts[a],
            )
        )

        for method, cores in groups.items():
            for core in cores:
                methods[method].append((a, core))
                additions[a, core] = expand(
                    core=core,
                    scores=scores,
                    stamps=stamps,
                )

        ranked = search(
            known=known[a],
            panel=panel,
            scores=scores,
            stamps=stamps,
        )

        for topic, ix in ranked.items():
            guided[a, topic] = ix

    return methods, additions, guided


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--review", action="store_true")
    args = parser.parse_args()
    data, panels, vectors = prepare(cache=args.cache)
    texts = [inputs(data=panel) for panel in panels]

    methods, additions, guided = propose(
        panels=panels,
        texts=texts,
        vectors=vectors,
        known=reference(data=data),
    )

    rows = review_order(
        additions=additions,
        guided=guided,
    )

    grades = annotate(
        rows=rows,
        texts=texts,
        review=args.review,
    )

    if args.review:
        return

    methods["unique"] = list(additions)
    result = {
        "sizes": list(map(len, panels)),
        "discovery": {
            name: summarize(
                keys=keys,
                grades=grades,
                additions=additions,
            )
            for name, keys in methods.items()
        },
        "guided": control_counts(
            data=data,
            panels=panels,
            guided=guided,
            grades=grades,
        ),
    }

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
