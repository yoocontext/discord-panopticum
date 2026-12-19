from pathlib import Path

import bench
import numpy as np
from panels import histories
from repeat import unique
from sample import inputs


def prepare(
    *,
    cache: Path | None,
    start: int = 0,
    count: int = 3,
) -> tuple:
    data = histories(
        start=start,
        count=count,
    )
    panels = []

    for turns in data:
        turns.sort(key=lambda t: (t[0][0].time, t[0][0].key))
        ix = unique(
            texts=inputs(data=turns),
            stamps=np.array([t[0][0].time for t in turns]),
        )

        panels.append([turns[i] for i in ix])

    vectors = bench.embeddings(
        texts=inputs(data=sum(panels, [])),
        cache=cache,
    )

    return (
        data,
        panels,
        np.split(vectors, np.cumsum(list(map(len, panels)))[:-1]),
    )
