"""Measure recovery of target messages and all parts of labelled utterances."""

import json
from pathlib import Path

import numpy as np
from dataset import (
    fingerprint,
    load,
    verify,
)
from grouping import continues
from local_model import encode


def units(
    *,
    pool: dict,
    labels: dict | None = None,
) -> list:
    groups = []

    for key, group in pool.items():
        if labels is not None and key not in labels:
            continue

        for i, current in enumerate(group, 1):
            if not current.text:
                continue

            if i == 1 or not group[i - 2].text:
                groups.append([(key, i)])
                continue

            previous = group[i - 2]

            if labels is None:
                join = continues(
                    previous=previous,
                    current=current,
                    seconds=30,
                    guard=True,
                )
            else:
                join = i in labels[key]["joins"]

            if not join:
                groups.append([])

            groups[-1].append((key, i))

    return groups


def ranking(
    *,
    scores: np.ndarray,
    groups: list,
) -> list:
    return [
        item for i in np.argsort(-scores, kind="stable") for item in groups[i]
    ]


def representations(
    *,
    pool: dict,
    groups: list,
    queries: list,
    model: Path,
) -> tuple:
    keys = [k for g in groups for k in g]
    texts = {k: pool[k[0]][k[1] - 1].text for k in keys}
    prefix = "title: none | text: "
    plain = [prefix + s for s in texts.values()]
    joined = [prefix + "\n".join(texts[k] for k in g) for g in groups]
    questions = ["task: search result | query: " + q["query"] for q in queries]

    vec = encode(
        texts=set(plain + joined + questions),
        prefix="",
        model=model,
        device="mps",
        max_length=128,
    )

    q = np.stack([vec[s] for s in questions])
    matrix = np.stack([vec[s] for s in plain])
    combined = np.stack([vec[s] for s in joined])
    positions = {key: i for i, key in enumerate(keys)}
    pooled = np.stack(
        [matrix[[positions[k] for k in g]].mean(axis=0) for g in groups]
    )
    pooled /= np.linalg.norm(pooled, axis=1, keepdims=True)
    ids = [i for i, g in enumerate(groups) for _ in g]
    direct = q @ matrix.T
    fused = q @ combined.T
    means = q @ pooled.T

    return keys, {
        "message": direct,
        "joined": fused,
        "mean": means,
        "message_joined": direct + 0.5 * fused[:, ids],
        "message_mean": direct + 0.5 * means[:, ids],
    }


def score(
    *,
    pool: dict,
    queries: list,
    labels: dict,
    model: Path,
) -> dict:
    groups = units(pool=pool)
    truth = units(
        pool=pool,
        labels=labels,
    )
    expected = {k: g for g in truth for k in g}
    predicted = {k: g for g in groups for k in g}
    keys, matrices = representations(
        pool=pool,
        groups=groups,
        queries=queries,
        model=model,
    )
    singles = [[k] for k in keys]
    rows = []

    for i, query in enumerate(queries):
        orders = {
            name: ranking(
                scores=scores[i],
                groups=groups if name in ("joined", "mean") else singles,
            )
            for name, scores in matrices.items()
        }
        direct = orders["message"]
        members = predicted[direct[0]]
        orders["expand_first"] = list(
            dict.fromkeys([direct[0]] + members + direct)
        )
        targets = [
            (query["window"], int(pos)) for pos in query["targets"].split(",")
        ]
        full = [expected[k] for k in targets]
        multipart = all(len(g) > 1 for g in full)

        rows.append(
            {
                "multipart": multipart,
                "context": query["kind"] == "context",
                "hits": {
                    name: min(order.index(k) + 1 for k in targets)
                    for name, order in orders.items()
                },
                "whole": {
                    name: any(set(g) <= set(order[:5]) for g in full)
                    for name, order in orders.items()
                },
            }
        )

    return {
        "messages": len(keys),
        "units": len(groups),
        "all": summarize(rows=rows),
        "multipart": summarize(rows=[r for r in rows if r["multipart"]]),
        "context": summarize(rows=[r for r in rows if r["context"]]),
    }


def summarize(
    *,
    rows: list,
) -> dict:
    results = {}

    for name in rows[0]["hits"]:
        ranks = [r["hits"][name] for r in rows]
        results[name] = {
            "hit1": ranks.count(1),
            "hit5": sum(rank <= 5 for rank in ranks),
            "whole5": sum(r["whole"][name] for r in rows),
        }

    return {"n": len(rows), "methods": results}


def run() -> dict:
    root = Path(__file__).resolve().parents[1] / "benchmark"
    ref = json.loads((root / "results.json").read_text())

    for name, expected in ref["inputs"].items():
        verify(
            file=root / name,
            expected=expected,
        )

    model = Path.home() / "models/embeddinggemma-2"
    verify(
        file=model / "model.safetensors",
        expected="197a32965d4b1105faf060417baa899e193fb73cd401f42ec9295234d5553d79",
    )

    base = Path.home() / "Downloads"
    pools, labels, qs = load(
        old=base / "dump.backup",
        new=base / "open-influence-sldr.backup",
    )
    output = {}

    for split, pool in pools.items():
        if fingerprint(pool=pool) != ref[split]["fingerprint"]:
            raise ValueError("Changed inputs")

        output[split] = score(
            pool=pool,
            labels=labels,
            model=model,
            queries=[q for q in qs if q["window"] in pool],
        )

    return output


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
