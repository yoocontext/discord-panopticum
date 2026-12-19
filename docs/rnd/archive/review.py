"""Blind review of cross-day pairs, without account identifiers."""

import hashlib
import random
import re
from collections import Counter
from pathlib import Path

import numpy as np
from adaptive import (
    detect,
    graphs,
)


def clusters(
    *,
    matrix: np.ndarray,
) -> dict:
    networks = graphs(matrix=matrix)

    return {
        method: detect(
            weights=networks[method],
            seed=42,
        )
        for method in ("union", "mutual", "mutual_z0")
    }


def pairs(
    *,
    matrix: np.ndarray,
    texts: list,
    stamps: np.ndarray,
    labels: dict,
    rng: random.Random,
) -> list:
    eligible = [
        i for i, t in enumerate(texts) if len(re.findall(r"\w+", t)) >= 3
    ]
    similarity = matrix @ matrix.T
    rng.shuffle(eligible)
    cases = []

    for i in eligible:
        pool = [
            j
            for j in eligible
            if abs(stamps[i] - stamps[j]) >= 86400
            and texts[i].casefold() != texts[j].casefold()
        ]
        same = [j for j in pool if labels["union"][j] == labels["union"][i]]

        if not same:
            continue

        nearest = max(pool, key=lambda j: similarity[i, j])
        choices = {
            "random": rng.choice(pool),
            "union": rng.choice(same),
            "nearest": nearest,
        }

        for name in ("mutual", "mutual_z0"):
            candidates = [j for j in pool if labels[name][j] == labels[name][i]]

            if candidates:
                choices[name] = rng.choice(candidates)

        cases.append((texts[i], {k: texts[j] for k, j in choices.items()}))

        if len(cases) == 5:
            break

    return cases


def blinded(
    *,
    cases: list,
) -> list:
    unique = sorted({(a, b) for a, items in cases for b in items.values()})
    random.Random(120).shuffle(unique)

    return unique


def grade(
    *,
    cases: list,
    file: str = "review.txt",
) -> dict:
    sequence = blinded(cases=cases)
    signature = hashlib.sha256(repr(sequence).encode()).hexdigest()
    lines = Path(__file__).with_name(file).read_text().splitlines()

    if lines[0] != signature:
        raise ValueError("Pairs changed. Create a separate blind review.")

    scores = dict(zip(sequence, "".join(lines[1:]), strict=True))
    totals = {
        k: Counter()
        for k in sorted({name for _, items in cases for name in items})
    }

    for a, items in cases:
        for name, counts in totals.items():
            value = scores[a, items[name]] if name in items else "-"
            counts[value] += 1

    return {
        "anchors": len(cases),
        "unique": len(sequence),
        "scores": totals,
    }


def strongest(
    *,
    matrix: np.ndarray,
    texts: list,
    stamps: np.ndarray,
) -> list:
    similarity = matrix @ matrix.T
    valid = np.array([len(re.findall(r"\w+", t)) >= 4 for t in texts])
    available = (
        (np.abs(stamps[:, None] - stamps[None, :]) >= 86400)
        & valid[:, None]
        & valid[None, :]
    )
    i, j = np.nonzero(np.triu(available, 1))
    order = np.argsort(-similarity[i, j], kind="stable")
    used = set()
    result = []

    for p in order:
        a, b = i[p], j[p]

        if a in used or b in used or texts[a].casefold() == texts[b].casefold():
            continue

        result.append((texts[a], {"strongest": texts[b]}))
        used.update((a, b))

        if len(result) == 5:
            break

    return result
