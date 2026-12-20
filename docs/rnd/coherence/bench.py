"""Recompute cluster proposals against the same masked text pairs."""

import argparse
import hashlib
import json
import random
import re
from pathlib import Path

import compact
import contextual
import lexical
import numpy as np
from frozen import membership
from local_model import encode
from review import blinded, clusters
from sample import inputs, sample
from scoring import cohorts
from sklearn.feature_extraction.text import TfidfVectorizer


def embeddings(*, texts: list, cache: Path | None) -> np.ndarray:
    signature = hashlib.sha256(repr(texts).encode()).hexdigest()
    if cache and cache.exists():
        with np.load(cache, allow_pickle=False) as saved:
            if str(saved["signature"]) != signature:
                raise ValueError("Cache does not match the sample")
            return saved["matrix"]

    vectors = encode(
        texts=set(texts),
        model=Path.home() / "models/embeddinggemma-2",
        device="mps",
        prefix="title: none | text: ",
        max_length=128,
    )

    matrix = np.stack([vectors[t] for t in texts]).astype(np.float64)
    if cache:
        with cache.open("xb") as f:
            np.savez(f, matrix=matrix, signature=signature)
    return matrix


def proposals(*, data: list, matrix: np.ndarray, indices: list) -> dict:
    group = [data[i] for i in indices]
    vectors = matrix[indices]
    return {
        "union": clusters(matrix=vectors)["union"],
        "context": contextual.partition(
            data=data, matrix=matrix, indices=indices
        ),
        "lexical": lexical.partition(data=group, matrix=vectors),
        "compact": compact.partition(data=group, matrix=vectors),
    }


def examples(
    *, texts: list, mask: np.ndarray, scores: np.ndarray, name: str
) -> list:
    i, j = np.nonzero(np.triu(mask, 1))
    used = set()
    rows = []
    for p in np.argsort(-scores[i, j], kind="stable"):
        a, b = i[p], j[p]
        if a in used or b in used:
            continue
        rows.append((texts[a], {name: texts[b]}))
        used.update((a, b))
        if len(rows) == 5:
            break
    return rows


def collect(*, data: list, matrix: np.ndarray) -> tuple:
    rng = random.Random(149)
    cases = []
    best = []
    stats = []
    partitions = []
    for indices in cohorts(data=data):
        group = [data[i] for i in indices]
        texts = inputs(data=group)
        stamps = np.array([t[0][0].time for t in group])
        valid = np.array([len(re.findall(r"\w+", t)) >= 4 for t in texts])
        folded = np.array([t.casefold() for t in texts])
        mask = (
            valid[:, None]
            & valid[None, :]
            & (np.abs(stamps[:, None] - stamps[None, :]) >= 86400)
            & (folded[:, None] != folded[None, :])
        )
        labels = proposals(data=data, matrix=matrix, indices=indices)
        partitions.append(labels)
        links = {
            k: mask & (v[:, None] == v[None, :]) for k, v in labels.items()
        }
        links["supported"] = links["lexical"] & links["compact"]
        stats.append(
            {
                k: int(m.any(axis=1).sum())
                for k, m in {"eligible": mask, **links}.items()
            }
        )
        for i in rng.sample(np.flatnonzero(mask.any(axis=1)).tolist(), 5):
            order = np.flatnonzero(mask[i]).tolist()
            rng.shuffle(order)
            choices = {}
            # keep the review panel fixed when adding new partitions
            for name in ("union", "context", "lexical", "compact"):
                m = links[name]
                j = next((x for x in order if m[i, x]), None)
                if j is not None:
                    choices[name] = texts[j]
            cases.append((texts[i], choices))
        vectors = matrix[indices]
        cosine = vectors @ vectors.T
        words = TfidfVectorizer(
            analyzer="char_wb", ngram_range=(4, 5), sublinear_tf=True
        ).fit_transform(texts)
        hybrid = cosine + 0.5 * (words @ words.T).toarray()
        for name, allowed, scores in [
            ("cosine", mask, cosine),
            ("hybrid", mask, hybrid),
            ("supported", links["lexical"] & links["compact"], hybrid),
        ]:
            best.extend(
                examples(texts=texts, mask=allowed, scores=scores, name=name)
            )
    return cases, best, stats, partitions


def run() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--review", action="store_true")
    parser.add_argument("--holdout", action="store_true")
    args = parser.parse_args()
    data = sample(offset=20 if args.holdout else 0)
    matrix = embeddings(texts=inputs(data=data), cache=args.cache)
    cases, best, stats, partitions = collect(data=data, matrix=matrix)
    if args.holdout:
        cases = []
    sequence = blinded(cases=cases + best)
    signature = hashlib.sha256(repr(sequence).encode()).hexdigest()
    if args.review:
        print(signature)
        for i, (a, b) in enumerate(sequence, 1):
            print(i, " ".join(a.split())[:110], "|", " ".join(b.split())[:110])
        return
    lines = (
        Path(__file__)
        .with_name("holdout.txt" if args.holdout else "labels.txt")
        .read_text()
        .splitlines()
    )
    if lines[0] != signature:
        raise ValueError("Pairs changed. Review them before scoring.")
    scores = dict(zip(sequence, "".join(lines[1:]), strict=True))
    if not set(scores.values()) <= set("+~?0"):
        raise ValueError("Invalid labels")
    report = {
        "sample_turns": len(data),
        "cohorts": len(stats),
        "reviewed": len(sequence),
        "co_membership": membership(
            data=data,
            partitions=partitions,
            scores=scores,
        ),
        "eligible_counts": {k: sum(s[k] for s in stats) for k in stats[0]},
    }
    for section, rows in [("random_member", cases), ("showcase", best)]:
        if not rows:
            continue
        summary = {}
        for name in sorted({k for _, choices in rows for k in choices}):
            values = [
                scores[a, choices[name]]
                for a, choices in rows
                if name in choices
            ]
            summary[name] = {key: values.count(key) for key in "+~?0"}
            summary[name]["missing"] = 5 * len(stats) - len(values)
        report[section] = summary
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    run()
