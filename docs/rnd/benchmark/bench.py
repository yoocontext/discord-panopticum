"""Reproducible, offline development and regression benchmark."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from dataset import (
    fingerprint,
    load,
    verify,
)
from dialogue import (
    aggregate,
    window,
)
from retrieval import evaluate


def search_metrics(
    *,
    rows: list,
) -> dict:
    results = {}

    for method in rows[0]["ranks"]:
        ranks = [r["ranks"][method] for r in rows]

        results[method] = {
            "n": len(rows),
            "hit1": ranks.count(1),
            "hit5": sum(rank is not None and rank <= 5 for rank in ranks),
            "mrr100": round(sum(1 / r for r in ranks if r) / len(rows), 5),
        }

    return results


def per_split(
    *,
    pool: dict,
    labels: dict,
    queries: list,
    args,
) -> dict:
    tasks = [q for q in queries if q["window"] in pool]
    rows, vectors = evaluate(
        pool=pool,
        queries=tasks,
        model=args.model,
        device=args.device,
        socket=args.socket,
    )
    windows = {}

    for name, label in labels.items():
        if name not in pool:
            continue

        matrix = np.stack(
            [
                vectors.get((name, i), np.zeros(768, dtype=np.float32))
                for i in range(1, 17)
            ]
        )
        windows[name] = window(
            group=pool[name],
            label=label,
            matrix=matrix,
        )

    strata = sorted({key.split(".")[1] for key in windows})
    kinds = sorted({q["kind"] for q in tasks})

    return {
        "fingerprint": fingerprint(pool=pool),
        "searchable": len(vectors),
        "search": search_metrics(rows=rows),
        "by_query": {
            k: search_metrics(rows=[r for r in rows if r["kind"] == k])
            for k in kinds
        },
        "ranks": {
            name: [row["ranks"][name] for row in rows]
            for name in rows[0]["ranks"]
        },
        **aggregate(rows=list(windows.values())),
        "by_window": {
            k: aggregate(
                rows=[
                    v for name, v in windows.items() if name.split(".")[1] == k
                ]
            )
            for k in strata
        },
    }


def select(
    *,
    dev: dict,
) -> dict:
    return {
        "search": max(
            dev["search"],
            key=lambda k: (
                dev["search"][k]["hit5"],
                dev["search"][k]["mrr100"],
            ),
        ),
        "joins": max(dev["joins"], key=lambda k: dev["joins"][k]["f1"]),
        "groups": max(
            dev["groups"], key=lambda k: dev["groups"][k]["macro_f1"]
        ),
        "context": max(dev["context"], key=lambda k: dev["context"][k]["p4"]),
    }


def run(
    *,
    args,
) -> dict:
    verify(
        file=args.model / "model.safetensors",
        expected="197a32965d4b1105faf060417baa899e193fb73cd401f42ec9295234d5553d79",
    )

    pools, labels, queries = load(
        old=args.old,
        new=args.new,
    )
    report = {
        "device": args.device,
        "inputs": {
            name: hashlib.sha256(
                Path(__file__).with_name(name).read_bytes()
            ).hexdigest()
            for name in ("labels.tsv", "queries.tsv")
        },
    }

    report["dev"] = per_split(
        pool=pools["dev"],
        labels=labels,
        queries=queries,
        args=args,
    )
    report["selected"] = select(dev=report["dev"])

    if not args.dev:
        report["test"] = per_split(
            pool=pools["test"],
            labels=labels,
            queries=queries,
            args=args,
        )

    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    downloads = Path.home() / "Downloads"
    cli.add_argument("--old", type=Path, default=downloads / "dump.backup")
    cli.add_argument(
        "--new", type=Path, default=downloads / "open-influence-sldr.backup"
    )
    cli.add_argument(
        "--model", type=Path, default=Path.home() / "models/embeddinggemma-2"
    )
    cli.add_argument("--device", choices=("cpu", "mps"), default="mps")
    cli.add_argument("--socket", type=Path, required=True)
    cli.add_argument("--dev", action="store_true")
    print(json.dumps(run(args=cli.parse_args()), indent=2))
