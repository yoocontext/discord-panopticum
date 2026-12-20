import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from corpus_view import prepare
from nuclei_groups import groups, robustness
from ranking import clean_vectors
from real_topics import recurrence
from sample import inputs
from signals import read
from study import digest


def transfer(*, cache):
    _, panels, vectors = prepare(cache=None, start=9, count=12)
    texts = [inputs(data=p) for p in panels]
    clean, updated, _ = clean_vectors(texts=texts, vectors=vectors, cache=cache)
    results = []
    for a, panel in enumerate(panels):
        batch = dict(
            texts=clean[a],
            matrix=updated[a],
            stamps=np.array([t[0][0].time for t in panel]),
        )
        ranked = groups(**batch)
        trials = robustness(**batch, seed=2700 + a, ranked=ranked)
        results.append(
            [
                (core, counts, len(members))
                for (_, _, core, members), counts in zip(
                    ranked, trials, strict=True
                )
            ]
        )
    keys = sorted(
        [(a, c) for a, r in enumerate(results) for c, _, _ in r],
        key=lambda x: digest(value=x),
    )
    grades = read(
        path=Path("../transfer/labels.txt"),
        keys=keys,
        signature=digest(value=(texts, keys)),
    )
    rows = [
        [(grades[a, c], counts, size) for c, counts, size in r]
        for a, r in enumerate(results)
    ]
    summary = dict(
        turns=sum(map(len, texts)),
        samples=len(rows),
        empty=sum(not r for r in rows),
    )
    for k in (1, 3, 6, None):
        selected = [x for r in rows for x in r[:k]]
        summary[str(k) if k else "all"] = dict(
            total=len(selected), correct=sum(g == "T" for g, _, _ in selected)
        )
    for correct in (True, False):
        subset = [
            (counts, size)
            for r in rows
            for g, counts, size in r
            if (g == "T") == correct
        ]
        summary["topic" if correct else "other"] = dict(
            recovery=np.sum([c for c, _ in subset], axis=0).tolist(),
            members=sum(s for _, s in subset),
        )
    return summary


if __name__ == "__main__":
    with TemporaryDirectory() as work:
        print(
            json.dumps(
                dict(
                    transfer=transfer(cache=Path(work)), recurrence=recurrence()
                ),
                indent=2,
            )
        )
