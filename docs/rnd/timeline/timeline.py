"""Measure group changes separately from changes in the display."""

import argparse
import json
from pathlib import Path

import igraph
import leidenalg
import numpy as np
from experiment import (
    communities,
    corpus,
    quality,
    stability,
)
from local_model import encode
from scipy.linalg import orthogonal_procrustes
from scipy.spatial.distance import cdist
from umap import UMAP


def nearest(
    *,
    points: np.ndarray,
    metric: str,
) -> np.ndarray:
    distances = cdist(points, points, metric=metric)
    np.fill_diagonal(distances, np.inf)

    return np.argsort(distances, kind="stable")[:, :5]


def extend(
    *,
    matrix: np.ndarray,
    old: np.ndarray,
) -> np.ndarray:
    similarity = matrix @ matrix.T
    np.fill_diagonal(similarity, -np.inf)
    near = np.argsort(-similarity, kind="stable")[:, :5]
    edges = {
        tuple(sorted((i, int(j)))) for i, row in enumerate(near) for j in row
    }
    graph = igraph.Graph(
        n=len(matrix),
        edges=sorted(edges),
    )

    start = int(old.max()) + 1
    count = len(matrix) - len(old)
    labels = old.tolist() + list(range(start, start + count))
    partition = leidenalg.ModularityVertexPartition(
        graph,
        initial_membership=labels,
    )
    optimizer = leidenalg.Optimiser()
    optimizer.set_rng_seed(42)

    optimizer.optimise_partition(
        partition,
        is_membership_fixed=[True] * len(old) + [False] * count,
    )
    updated = np.array(partition.membership)
    assert (
        stability(
            old=old,
            new=updated,
        )["jaccard"]
        == 1
    )

    return updated


def coordinate_drift(
    *,
    old: np.ndarray,
    new: np.ndarray,
) -> float:
    x = old.astype(np.float64)
    y = new.astype(np.float64)
    x -= x.mean(axis=0)
    y -= y.mean(axis=0)
    x /= np.linalg.norm(x)
    y /= np.linalg.norm(y)
    rotation, _ = orthogonal_procrustes(y, x)

    return round(float(np.linalg.norm(y @ rotation - x)), 4)


def overlap(
    *,
    left: np.ndarray,
    right: np.ndarray,
) -> np.ndarray:
    return (left[:, :, None] == right[:, None, :]).any(axis=2).mean(axis=1)


def layout_quality(
    *,
    matrix: np.ndarray,
    old: np.ndarray,
    new: np.ndarray,
) -> dict:
    n = len(old)
    preserved = overlap(
        left=nearest(
            points=matrix,
            metric="cosine",
        ),
        right=nearest(
            points=new,
            metric="euclidean",
        ),
    )

    metrics = {"recall5": round(float(preserved.mean()), 4)}

    if n:
        retained = overlap(
            left=nearest(
                points=old,
                metric="euclidean",
            ),
            right=nearest(
                points=new[:n],
                metric="euclidean",
            ),
        )
        metrics.update(
            old_retention5=round(float(retained.mean()), 4),
            relative_motion=coordinate_drift(
                old=old,
                new=new[:n],
            ),
            new_recall5=round(float(preserved[n:].mean()), 4),
        )

    return metrics


def membership_quality(
    *,
    topics: np.ndarray,
    old: np.ndarray,
    new: np.ndarray,
) -> dict:
    scores = quality(
        labels=new,
        topics=topics,
    )

    if len(old):
        i, j = np.triu_indices(len(new), k=1)
        recent = j >= len(old)
        actual = (topics[i] == topics[j]) & recent
        same = (new[i] == new[j]) & recent
        f1 = 2 * (actual & same).sum() / (actual.sum() + same.sum())

        scores["new_pair_f1"] = round(float(f1), 4)
        scores["old_points"] = stability(
            old=old,
            new=new,
        )

    return scores


def fit(
    *,
    matrix: np.ndarray,
) -> UMAP:
    model = UMAP(
        n_neighbors=10,
        compatibility_layout=True,
        min_dist=0.1,
        metric="cosine",
        random_state=42,
        transform_seed=42,
        n_jobs=1,
    )

    return model.fit(matrix)


def measure(
    *,
    matrix: np.ndarray,
    stages: dict,
    topics: np.ndarray,
) -> dict:
    groups = {}
    layouts = {}
    report = {}
    reference = None
    start = 0

    for stage, end in stages.items():
        current = matrix[:end]
        labels = communities(
            matrix=current,
            seed=42,
        )
        model = fit(matrix=current)

        if reference is None:
            reference = model
            fixed = labels
            anchored = model.embedding_
        else:
            fixed = extend(
                matrix=current,
                old=groups["fixed"],
            )
            added = reference.transform(current[start:])
            anchored = np.vstack([layouts["transform"], added])

        updated = {"refit": labels, "fixed": fixed}
        coords = {"refit": model.embedding_, "transform": anchored}

        report[stage] = {
            "size": end,
            "clusters": {
                k: membership_quality(
                    topics=topics[:end],
                    old=groups.get(k, np.empty(0)),
                    new=v,
                )
                for k, v in updated.items()
            },
            "layout": {
                k: layout_quality(
                    matrix=current,
                    old=layouts.get(k, np.empty(0)),
                    new=v,
                )
                for k, v in coords.items()
            },
        }
        groups, layouts, start = updated, coords, end

    return report


def run(
    *,
    model: Path,
    device: str,
) -> dict:
    texts, topics, stages = corpus()

    vectors = encode(
        texts=set(texts),
        prefix="title: none | text: ",
        model=model,
        device=device,
    )
    matrix = np.stack([vectors[t] for t in texts]).astype(np.float64)

    return measure(
        matrix=matrix,
        stages=stages,
        topics=np.array(topics),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument(
        "--model", type=Path, default=Path.home() / "models/embeddinggemma-2"
    )
    cli.add_argument("--device", default="mps", choices=("mps", "cpu"))
    print(json.dumps(run(**vars(cli.parse_args())), indent=2))
