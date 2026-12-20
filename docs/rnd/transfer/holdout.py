from pathlib import Path

import numpy as np
from corpus_view import prepare
from measures import evaluate_author
from ranking import clean_vectors
from sample import inputs
from study import digest


def holdout(*, cache: Path) -> tuple:
    cache.mkdir(exist_ok=True)
    _, panels, vectors = prepare(cache=cache / "full.npz", start=9, count=12)
    texts = [inputs(data=p) for p in panels]
    clean, updated, _ = clean_vectors(texts=texts, vectors=vectors, cache=cache)
    authors = []

    for a, panel in enumerate(panels):
        rows, _ = evaluate_author(
            author=a,
            texts=clean[a],
            matrix=updated[a],
            stamps=np.array([t[0][0].time for t in panel]),
            cache=cache,
        )

        authors.append(rows)

    keys = sorted(
        [(a, c) for a, rows in enumerate(authors) for c in rows],
        key=lambda x: digest(value=x),
    )

    return authors, texts, keys, digest(value=(texts, keys))


def review(*, texts: list, keys: list, signature: str) -> None:
    print(signature)

    for n, (a, core) in enumerate(keys):
        print(n, " | ".join(" ".join(texts[a][i].split())[:90] for i in core))
