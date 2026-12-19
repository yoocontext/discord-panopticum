"""Replay the two annotated examples from #23 against all later turns."""

from pathlib import Path

import numpy as np
from panels import select
from repeat import unique
from sample import inputs
from study import digest


def reference(
    *,
    data: list,
) -> list:
    panels = select(histories_data=data)
    header, *rows = Path("../recurrence/labels.txt").read_text().splitlines()

    if header != digest(value=panels):
        raise ValueError("Reference sample changed")

    result = []

    for a, panel in enumerate(panels):
        stamps = np.array([t[0][0].time for t in panel])

        ix = unique(
            texts=inputs(data=panel),
            stamps=stamps,
        )

        known = {}

        for row in rows:
            number, topic, *indices = row.split()

            if int(number) != a:
                continue

            marked = set(map(int, indices))
            positive = [i for i in ix if i in marked]
            first = positive[0]
            second = next(
                i for i in positive if stamps[i] - stamps[first] >= 86400
            )
            known[topic] = (panel[first], panel[second])

        result.append(known)

    return result


def search(
    *,
    known: dict,
    panel: list,
    scores: np.ndarray,
    stamps: np.ndarray,
) -> dict:
    result = {}

    for name, (first, second) in known.items():
        anchors = [panel.index(first), panel.index(second)]
        mean = scores[anchors].mean(axis=0)
        pool = np.flatnonzero(stamps >= second[0][0].time + 86400)
        order = pool[np.argsort(-mean[pool], kind="stable")]
        result[name] = order[:10].tolist()

    return result


def control_counts(
    *,
    data: list,
    panels: list,
    guided: dict,
    grades: dict,
) -> dict:
    previous = select(histories_data=data)
    result = {}

    for (a, topic), ix in guided.items():
        seen = {t[0][0].key for t in previous[a]}
        outside = [i for i in ix if panels[a][i][0][0].key not in seen]
        _, hits = grades[a, topic]
        result[f"{a}_{topic}"] = {
            "hits": sum(hits.values()),
            "outside": len(outside),
            "outside_hits": sum(hits[i] for i in outside),
        }

    return result
