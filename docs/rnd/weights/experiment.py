"""Measure topic retention against disjoint synthetic reference messages."""

import csv
import json
from pathlib import Path

import numpy as np
from evaluate import filters
from local_model import encode


def read(
    *,
    path: Path,
) -> list:
    with path.open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def references() -> tuple:
    path = Path(__file__).parent.parent / "constellations" / "synthetic.tsv"
    texts = []
    topics = []

    for row in read(path=path):
        for stage in ("first", "growth", "arrival"):
            if row[stage] != "-":
                texts.append(row[stage])
                topics.append(row["topic"])

    return texts, np.array(topics)


def variants(
    *,
    row: dict,
    index: int,
) -> dict:
    first, last = row["first"], row["last"]
    reaction = ("ахахах", "😂", "+", "кек")[index % 4]
    filler = ("ну", "короче", "кстати", "в общем")[index % 4]

    return {
        "clean": [first, last],
        "reaction": [reaction, first, last],
        "duplicate": [first, last, last],
        "filler": [first, filler, last],
        "mixed": [reaction, first, filler, last, last],
    }


def information_weights(
    *,
    parts: list,
) -> list:
    seen = set()
    weights = []

    for part in parts:
        flags = filters(
            text=part,
            repeated=part.casefold() in seen,
            reply=False,
        )

        weights.append(0.1 if flags["repeat"] else 1.0)
        seen.add(part.casefold())

    return weights


def unit(
    *,
    vector: np.ndarray,
) -> np.ndarray:
    return vector / np.linalg.norm(vector)


def methods(
    *,
    parts: list,
    vectors: dict,
) -> dict:
    matrix = np.stack([vectors[p] for p in parts])
    weights = np.array(information_weights(parts=parts), dtype=matrix.dtype)

    return {
        "mean": unit(vector=matrix.mean(axis=0)),
        "weighted": unit(
            vector=np.average(
                matrix,
                axis=0,
                weights=weights,
            )
        ),
        "joined": vectors["\n".join(parts)],
    }


def evaluate(
    *,
    matrix: np.ndarray,
    topics: np.ndarray,
    targets: np.ndarray,
    turns: np.ndarray,
    control: np.ndarray,
) -> dict:
    order = np.argsort(-(turns @ matrix.T), axis=1, kind="stable")
    matches = topics[order] == targets[:, None]
    ranks = np.argmax(matches, axis=1) + 1
    cosines = (turns * control).sum(axis=1)

    return {
        "top1": int(matches[:, 0].sum()),
        "same_topic_in_top5": int(matches[:, :5].sum()),
        "mrr": round(float((1 / ranks).mean()), 4),
        "cosine_to_own_clean": round(float(cosines.mean()), 5),
    }


def run() -> dict:
    docs, topics = references()
    rows = read(path=Path(__file__).with_name("turns.tsv"))
    targets = np.array([r["topic"] for r in rows])
    cases = [variants(row=r, index=i) for i, r in enumerate(rows)]
    texts = set(docs)

    for case in cases:
        for parts in case.values():
            texts.update(parts)
            texts.add("\n".join(parts))

    assert len(docs) == 110 and len(rows) == 40
    assert all((topics == goal).sum() == 10 for goal in targets)
    assert all(set(c["clean"]).isdisjoint(docs) for c in cases)

    vectors = encode(
        texts=texts,
        model=Path.home() / "models/embeddinggemma-2",
        device="mps",
        prefix="title: none | text: ",
        max_length=128,
    )

    matrix = np.stack([vectors[t] for t in docs])
    report = {}
    controls = {}

    for variant in cases[0]:
        encoded = [methods(parts=c[variant], vectors=vectors) for c in cases]
        report[variant] = {}

        for name in encoded[0]:
            turns = np.stack([r[name] for r in encoded])
            controls.setdefault(name, turns)

            report[variant][name] = evaluate(
                matrix=matrix,
                topics=topics,
                targets=targets,
                turns=turns,
                control=controls[name],
            )

    for variant in ("clean", "filler"):
        assert report[variant]["mean"] == report[variant]["weighted"]

    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
