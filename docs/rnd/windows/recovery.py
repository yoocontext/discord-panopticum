"""Measure dialogue recovery and cross-day matches on fixed author anchors."""

import argparse
import json
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import bench
import numpy as np
from corpus import read_channels
from partition import (
    metrics,
    partitions,
)
from sample import (
    inputs,
    turns,
)
from sklearn.preprocessing import normalize
from study import digest, eligible, read_labels
from topics import evidence


def windows() -> dict:
    channels = read_channels(
        archive=Path.home() / "Downloads/open-influence-sldr.backup",
        prefix="ds_",
    )
    channel = max((turns(channel=c, excluded=set()) for c in channels), key=len)

    return {
        name: channel[start : start + 160]
        for name, start in (("dev", 9280), ("fast", 5760), ("slow", 13120))
    }


def reconstruct(
    *,
    samples: dict,
    matrix: np.ndarray,
) -> tuple:
    report = {}
    combined = defaultdict(list)
    offset = 0

    for name, data in samples.items():
        header, *rows = Path(name + ".txt").read_text().splitlines()
        labels = "".join(rows)

        if digest(value=data) != header or len(labels) != len(data):
            raise ValueError(name)

        variants = partitions(
            data=data, matrix=matrix[offset : offset + len(data)], labels=labels
        )
        report[name] = {
            "messages": sum(map(len, data)),
            "minutes": round((data[-1][-1][0].time - data[0][0][0].time) / 60),
            "scores": {
                key: metrics(groups=groups, gold=variants["manual"])
                for key, groups in variants.items()
            },
        }

        for key, groups in variants.items():
            combined[key].extend([offset + i for i in g] for g in groups)

        offset += len(data)

    return report, combined


def anchors(
    *,
    groups: list,
    authors: list,
    texts: list,
) -> dict:
    panels = defaultdict(list)

    for group in groups:
        participants = {authors[i] for i in group}

        if len(participants) < 2:
            continue

        for author in sorted(participants):
            own = [i for i in group if authors[i] == author]
            anchor = max(own, key=lambda i: len(texts[i].split()))
            panels[author].append(anchor)

    return panels


def rank(
    *,
    panels: dict,
    texts: list,
    stamps: np.ndarray,
    matrix: np.ndarray,
    size: int,
) -> tuple:
    candidates = []
    contributors = 0

    for ix in panels.values():
        local = [texts[i] for i in ix]
        mask = eligible(texts=local, stamps=stamps[ix])

        if not mask.any():
            continue

        _, scores = evidence(texts=local, matrix=matrix[ix])
        before = len(candidates)

        for group in combinations(range(len(ix)), size):
            edges = list(combinations(group, 2))

            if all(mask[i, j] for i, j in edges):
                candidates.append(
                    (
                        min(scores[i, j] for i, j in edges),
                        tuple(ix[i] for i in group),
                    )
                )

        contributors += len(candidates) > before

    selected = []
    used = set()

    for _, group in sorted(candidates, reverse=True):
        if used.isdisjoint(group):
            selected.append(group)
            used.update(group)

    return selected[:10], len(candidates), contributors


def assess(
    *,
    panels: dict,
    texts: list,
    stamps: np.ndarray,
    variants: dict,
    size: int,
    path: Path,
    review: bool,
) -> dict:
    proposals = {}

    for name, vectors in variants.items():
        proposals[name], count, contributors = rank(
            panels=panels, texts=texts, stamps=stamps, matrix=vectors, size=size
        )

    unique = sorted(
        set().union(*proposals.values()), key=lambda group: digest(value=group)
    )

    if review:
        for n, group in enumerate(unique):
            print(
                n,
                " | ".join(
                    texts[i][: (115 if size == 2 else 75)].replace("\n", " ")
                    for i in group
                ),
            )

        print(digest(value=unique))

        return {}

    grades = read_labels(path=path, sequence=unique)

    return {
        "possible": count,
        "authors": contributors,
        "reviewed": len(unique),
        "hits": {
            name: [sum(grades[p] == "1" for p in rows), len(rows)]
            for name, rows in proposals.items()
        },
    }


def compare(
    *,
    data: list,
    texts: list,
    matrix: np.ndarray,
    combined: dict,
    review: bool,
) -> dict:
    authors = [t[0][0].author for t in data]
    panels = anchors(groups=combined["manual"], authors=authors, texts=texts)
    stamps = np.array([t[0][0].time for t in data])
    variants = {"anchor": matrix}

    for name in ("previous", "parallel", "manual"):
        own = matrix.copy()
        context = matrix.copy()

        for group in combined[name]:
            context[group] = matrix[group].mean(axis=0)

            for i in group:
                own[i] = matrix[
                    [j for j in group if authors[j] == authors[i]]
                ].mean(axis=0)

        variants[name] = normalize(
            0.75 * normalize(own) + 0.25 * normalize(context)
        )
        variants[name + "_context"] = normalize(context)

    return {
        name: assess(
            panels=panels,
            texts=texts,
            stamps=stamps,
            variants=variants,
            size=size,
            path=Path(name + ".txt"),
            review=review,
        )
        for size, name in [(2, "pairs"), (3, "triples")]
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--review", action="store_true")
    args = parser.parse_args()
    samples = windows()
    data = sum(samples.values(), [])
    texts = inputs(data=data)
    matrix = bench.embeddings(texts=texts, cache=args.cache)
    report, combined = reconstruct(samples=samples, matrix=matrix)
    report["ranking"] = compare(
        data=data,
        texts=texts,
        matrix=matrix,
        combined=combined,
        review=args.review,
    )

    if not args.review:
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
