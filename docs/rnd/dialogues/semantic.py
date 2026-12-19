"""Small fixed comparison of reply retrieval and speaker-label sensitivity."""

import argparse
import csv
import json
from collections import (
    Counter,
    defaultdict,
)
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

import numpy as np
from corpus import (
    Message,
    read_channels,
)
from grouping import (
    components,
    measure_pair,
)
from windows import samples


@dataclass(kw_only=True)
class Case:
    source: str
    question: Message
    previous: list[Message]
    answer: int


def select_cases(
    *,
    messages: list[Message],
    excluded: set[int],
    source: str,
) -> Iterator[Case]:
    positions = {m.key: k for k, m in enumerate(messages)}

    targets = [
        k
        for k, m in enumerate(messages)
        if k >= 50
        and m.key not in excluded
        and m.text
        and m.parent in positions
        and positions[m.parent] < k
        and messages[positions[m.parent]].text
    ]

    assert len(targets) >= 200

    for part in range(5):
        center = len(targets) * (2 * part + 1) // 10

        for k in targets[center - 20 : center + 20]:
            msg = messages[k]

            yield Case(
                source=source,
                question=msg,
                previous=messages[k - 50 : k][::-1],
                answer=k - positions[msg.parent] - 1,
            )


def cases(
    *,
    old: Path,
    new: Path,
) -> Iterator[Case]:
    excluded = set()

    for tag, file, prefix in (("A", old, ""), ("B", new, "ds_")):
        for index, messages in enumerate(
            read_channels(
                archive=file,
                prefix=prefix,
            ),
            start=1,
        ):
            yield from select_cases(
                messages=messages,
                excluded=excluded,
                source=f"{tag}{index}",
            )

            excluded.update(m.key for m in messages)


def rankers(
    *,
    case: Case,
    vectors: dict,
) -> dict[str, np.ndarray]:
    distance = np.arange(1, 51)
    same = np.array([m.author == case.question.author for m in case.previous])
    recent = -np.log(distance) - 2 * same
    matrix = np.stack([vectors[m.text] for m in case.previous])
    similarity = matrix @ vectors[case.question.text]
    similarity[[not m.text for m in case.previous]] = -1

    return {
        "previous": -distance,
        "structure": recent,
        "cosine": similarity,
        "mixed": recent + 6 * similarity,
    }


def retrieval(
    *,
    inputs: list[Case],
    vectors: dict,
) -> dict:
    result = defaultdict(Counter)

    for case in inputs:
        methods = rankers(
            case=case,
            vectors=vectors,
        )

        for tag in (case.source, "all"):
            summary = result[tag]
            summary["n"] += 1
            summary["in50"] += case.answer < 50

            for method, scores in methods.items():
                order = np.argsort(-scores, kind="stable").tolist()

                for k in (1, 5):
                    summary[f"{method}_{k}"] += case.answer in order[:k]

    return result


def formats(
    *,
    group: list[Message],
) -> dict[str, list[str]]:
    names = ("Маяк", "Филин", "Марс", "Лёд", "Лес", "Чай", "Луна", "Парк")
    ids = {}
    codes = [ids.setdefault(m.author, len(ids)) for m in group]

    return {
        "text": [m.text for m in group],
        "tag": [f"U{k + 1}: {m.text}" for k, m in zip(codes, group)],
        "shift": [f"U{k + 2}: {m.text}" for k, m in zip(codes, group)],
        "name": [f"{names[k % 8]}: {m.text}" for k, m in zip(codes, group)],
        "rename": [
            f"{names[(k + 3) % 8]}: {m.text}" for k, m in zip(codes, group)
        ],
    }


def nearby(
    *,
    matrix: np.ndarray,
) -> np.ndarray:
    similarity = matrix @ matrix.T
    np.fill_diagonal(similarity, -np.inf)

    return similarity.argmax(axis=1)


def changes(
    *,
    matrices: dict,
    result: dict,
) -> None:
    for source, target in (("tag", "shift"), ("name", "rename")):
        before, after = matrices[source], matrices[target]
        dots = (before * after).sum(axis=1)
        result[source]["n"] += len(dots)
        result[source]["cosine_sum"] += float(dots.sum())
        result[source]["changed"] += int(
            (nearby(matrix=before) != nearby(matrix=after)).sum()
        )


def evaluate_semantics(
    *,
    groups: dict,
    vectors: dict,
) -> dict:
    file = Path(__file__).with_name("labels.tsv")

    with file.open() as stream:
        labels = {
            row["window"]: row["groups"]
            for row in csv.DictReader(stream, delimiter="\t")
        }

    result = defaultdict(Counter)

    for key, group in groups.items():
        labels_here = labels[key]
        roots = components(
            messages=group,
            method="turn30",
        )

        matrices = {
            tag: np.stack([vectors[s] for s in texts])
            for tag, texts in formats(group=group).items()
        }

        changes(
            matrices=matrices,
            result=result,
        )

        for i, j in combinations(range(len(group)), 2):
            if "?" in (labels_here[i], labels_here[j]):
                continue

            actual = labels_here[i] == labels_here[j]
            sim = float(matrices["text"][i] @ matrices["text"][j])

            for cutoff in (0.4, 0.5, 0.6, 0.7, 0.8):
                measure_pair(
                    scores=result[f"core+{cutoff}"],
                    actual=actual,
                    linked=roots[i] == roots[j] or sim >= cutoff,
                )

            for variant, matrix in matrices.items():
                score = float(matrix[i] @ matrix[j])
                result[variant]["positive" if actual else "negative"] += score
                result[variant]["same" if actual else "different"] += 1

    return result


def run(
    *,
    old: Path,
    new: Path,
    model: Path,
    device: str,
) -> dict:
    from local_model import encode

    groups = dict(
        samples(
            old=old,
            new=new,
        )
    )
    inputs = list(
        cases(
            old=old,
            new=new,
        )
    )
    texts = {case.question.text for case in inputs}
    texts.update(m.text for case in inputs for m in case.previous)

    for group in groups.values():
        for variant in formats(group=group).values():
            texts.update(variant)

    vectors = encode(
        texts=texts,
        model=model,
        device=device,
    )

    return {
        "texts": len(texts),
        "retrieval": retrieval(
            inputs=inputs,
            vectors=vectors,
        ),
        "windows": evaluate_semantics(
            groups=groups,
            vectors=vectors,
        ),
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("old", type=Path)
    cli.add_argument("new", type=Path)
    cli.add_argument("model", type=Path)
    cli.add_argument("--device", default="cpu")
    print(json.dumps(run(**vars(cli.parse_args())), indent=2))
