"""Measure clustering and changes in old neighborhoods on synthetic turns."""

import argparse
import csv
import json
from pathlib import Path

import igraph
import leidenalg
import numpy as np
from local_model import encode
from sklearn.cluster import (
    HDBSCAN,
    AgglomerativeClustering,
    KMeans,
)
from sklearn.metrics import adjusted_rand_score


def corpus() -> tuple[list, list, dict]:
    with Path(__file__).with_name("synthetic.tsv").open() as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))

    texts = []
    topics = []
    stages = {}

    for stage in ("first", "growth", "arrival"):
        for row in rows:
            if row[stage] != "-":
                texts.append(row[stage])
                topics.append(row["topic"])

        stages[stage] = len(texts)

    assert len(set(texts)) == len(texts) == 110

    return texts, topics, stages


def communities(
    *,
    matrix: np.ndarray,
    seed: int,
) -> np.ndarray:
    similarity = matrix @ matrix.T
    np.fill_diagonal(similarity, -np.inf)
    nearest = np.argsort(-similarity, kind="stable")[:, :5]
    edges = {
        tuple(sorted((i, int(j)))) for i, row in enumerate(nearest) for j in row
    }

    graph = igraph.Graph(
        n=len(matrix),
        edges=sorted(edges),
    )

    partition = leidenalg.find_partition(
        graph,
        leidenalg.ModularityVertexPartition,
        seed=seed,
    )

    return np.array(partition.membership)


def partition(
    *,
    matrix: np.ndarray,
    seed: int,
) -> dict:
    fixed = KMeans(
        n_clusters=8,
        n_init=10,
        random_state=seed,
    )

    tree = AgglomerativeClustering(
        n_clusters=8,
        metric="cosine",
        linkage="average",
    )

    density = HDBSCAN(
        min_cluster_size=4,
        min_samples=2,
        metric="euclidean",
    )

    labels = density.fit_predict(matrix)

    # separate outliers must not become one artificial topic
    labels[labels < 0] = np.arange(len(matrix))[labels < 0] + len(matrix)

    return {
        "kmeans": fixed.fit_predict(matrix),
        "average": tree.fit_predict(matrix),
        "hdbscan": labels,
        "leiden": communities(
            matrix=matrix,
            seed=seed,
        ),
    }


def pairs(
    *,
    values: np.ndarray,
) -> np.ndarray:
    i, j = np.triu_indices(len(values), k=1)

    return values[i] == values[j]


def quality(
    *,
    labels: np.ndarray,
    topics: np.ndarray,
) -> dict:
    truth = pairs(values=topics)
    predicted = pairs(values=labels)
    hits = int((truth & predicted).sum())
    counts = np.unique(labels, return_counts=True)[1]
    singles = np.char.startswith(topics, "single")
    alone = np.array([(labels == v).sum() == 1 for v in labels])

    return {
        "ari": round(adjusted_rand_score(topics, labels), 4),
        "pair_f1": round(2 * hits / int(truth.sum() + predicted.sum()), 4),
        "groups": int((counts > 1).sum()),
        "isolated": int(alone.sum()),
        "true_singletons_kept": int((singles & alone).sum()),
    }


def stability(
    *,
    old: np.ndarray,
    new: np.ndarray,
) -> dict:
    previous = pairs(values=old)
    updated = pairs(values=new[: len(old)])
    retained = int((previous & updated).sum())
    union = int((previous | updated).sum())

    return {
        "ari": round(adjusted_rand_score(old, new[: len(old)]), 4),
        "jaccard": round(retained / union, 4) if union else 1.0,
        "broken": int((previous & ~updated).sum()),
        "added": int((~previous & updated).sum()),
    }


def score_stages(
    *,
    matrix: np.ndarray,
    topics: list,
    stages: dict,
) -> dict:
    results = {}
    previous = {}

    for stage, end in stages.items():
        labels = partition(
            matrix=matrix[:end],
            seed=42,
        )

        scores = {
            k: quality(
                labels=v,
                topics=np.array(topics[:end]),
            )
            for k, v in labels.items()
        }

        drift = {
            k: stability(
                old=v,
                new=labels[k],
            )
            for k, v in previous.items()
        }

        results[stage] = {
            "size": end,
            "quality": scores,
            "old_points": drift,
        }

        previous = labels

    trials = [
        partition(
            matrix=matrix,
            seed=i,
        )
        for i in range(5)
    ]

    results["seed_ari"] = {
        name: [round(adjusted_rand_score(v, t[name]), 4) for t in trials]
        for name, v in previous.items()
    }

    return results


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
    profiles = ("Document", "SentenceSimilarity", "Clustering")
    inputs = {prompts[name] + t for name in profiles for t in texts}

    vectors = encode(
        texts=inputs,
        prefix="",
        model=model,
        device=device,
    )

    report = {}

    for name in profiles:
        rows = [vectors[prompts[name] + t] for t in texts]
        report[name] = score_stages(
            matrix=np.stack(rows).astype(np.float64),
            topics=topics,
            stages=stages,
        )

    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument(
        "--model", type=Path, default=Path.home() / "models/embeddinggemma-2"
    )
    cli.add_argument("--device", default="mps", choices=("mps", "cpu"))
    print(json.dumps(run(**vars(cli.parse_args())), indent=2))
