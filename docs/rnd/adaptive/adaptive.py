"""Measure weak-edge pruning across synthetic snapshots and Leiden seeds."""

import argparse
import json
from pathlib import Path

import igraph
import leidenalg
import numpy as np
from experiment import (
    corpus,
    quality,
    stability,
)
from local_model import encode


def graphs(
    *,
    matrix: np.ndarray,
) -> dict:
    similarity = matrix @ matrix.T
    np.fill_diagonal(similarity, np.nan)
    nearest = np.argsort(-similarity, kind="stable")[:, :5]
    directed = np.zeros_like(similarity, dtype=bool)
    directed[np.arange(len(matrix))[:, None], nearest] = True
    mutual = directed & directed.T
    union = directed | directed.T

    # require the edge to stand out in both endpoint neighborhoods
    mean = np.nanmean(similarity, axis=1, keepdims=True)
    spread = np.nanstd(similarity, axis=1, keepdims=True)
    z = (similarity - mean) / spread
    strength = np.minimum(z, z.T)
    result = {
        "union": union,
        "mutual": mutual,
    }

    for name, mask in (("union", union), ("mutual", mutual)):
        for cutoff in (0, 1.5, 2, 2.5):
            result[f"{name}_z{cutoff}"] = np.where(
                mask, np.maximum(strength - cutoff, 0), 0
            )

    return result


def detect(
    *,
    weights: np.ndarray,
    seed: int,
) -> np.ndarray:
    rows, cols = np.nonzero(np.triu(weights, 1))
    graph = igraph.Graph(
        n=len(weights),
        edges=list(zip(rows.tolist(), cols.tolist(), strict=True)),
    )

    if not len(rows):
        return np.arange(len(weights))

    partition = leidenalg.find_partition(
        graph,
        leidenalg.ModularityVertexPartition,
        weights=None if weights.dtype == bool else weights[rows, cols].tolist(),
        seed=seed,
    )

    return np.array(partition.membership)


def summarize(
    *,
    topics: np.ndarray,
    partitions: list,
    previous: list,
) -> dict:
    metrics = []
    singles = int(np.char.startswith(topics, "single").sum())

    for i, labels in enumerate(partitions):
        values = quality(
            labels=labels,
            topics=topics,
        )

        correct = values["true_singletons_kept"]
        values["wrongly_isolated"] = values["isolated"] - correct
        values["singleton_f1"] = 2 * correct / (values["isolated"] + singles)

        if previous:
            values["old_ari"] = stability(
                old=previous[i],
                new=labels,
            )["ari"]

        metrics.append(values)

    averages = {
        k: round(float(np.mean([m[k] for m in metrics])), 4) for k in metrics[0]
    }

    return {
        **averages,
        "ari_by_seed": [m["ari"] for m in metrics],
    }


def run(
    *,
    model: Path,
    device: str,
) -> dict:
    texts, topics, stages = corpus()

    settings = json.loads(
        (model / "config_sentence_transformers.json").read_text()
    )
    prompts = settings["prompts"]

    # match the original batch composition and padding for numerical parity
    inputs = {
        prompts[name] + t
        for name in ("Document", "SentenceSimilarity", "Clustering")
        for t in texts
    }

    vectors = encode(
        texts=inputs,
        prefix="",
        model=model,
        device=device,
    )

    matrix = np.stack([vectors[prompts["Document"] + t] for t in texts]).astype(
        np.float64
    )
    seeds = [42, 0, 1, 2, 3, 4]
    report = {"seeds": seeds}
    previous = {}

    for stage, end in stages.items():
        if stage == "arrival":
            scores = {
                k: round(
                    sum(
                        report[s][k][metric]
                        for s in ("first", "growth")
                        for metric in ("ari", "singleton_f1")
                    )
                    / 4,
                    5,
                )
                for k in previous
            }

            report["dev_scores"] = scores
            report["selected"] = max(scores, key=scores.get)

        report[stage] = {}

        for name, weights in graphs(matrix=matrix[:end]).items():
            labels = [
                detect(
                    weights=weights,
                    seed=seed,
                )
                for seed in seeds
            ]

            report[stage][name] = summarize(
                topics=np.array(topics[:end]),
                partitions=labels,
                previous=previous.get(name, []),
            )

            previous[name] = labels

    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument(
        "--model", type=Path, default=Path.home() / "models/embeddinggemma-2"
    )
    cli.add_argument("--device", default="mps", choices=("mps", "cpu"))
    print(json.dumps(run(**vars(cli.parse_args())), indent=2))
