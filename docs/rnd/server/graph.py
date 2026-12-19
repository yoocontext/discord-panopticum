"""Restrict a sparse graph to edges between distinct authors."""

import re

import igraph
import leidenalg
import numpy as np
from sample import inputs
from sklearn.feature_extraction.text import TfidfVectorizer


def partition(
    *,
    data: list,
    matrix: np.ndarray,
    cross_only: bool,
) -> np.ndarray:
    texts = [
        " ".join(re.findall(r"[^\W_]{4,}", text.casefold()))
        for text in inputs(data=data)
    ]
    if not any(texts):
        return np.arange(len(texts))

    features = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(4, 5),
        sublinear_tf=True,
    ).fit_transform(texts)
    authors = np.array([t[0][0].author for t in data])
    centered = matrix - matrix.mean(axis=0)
    centered /= np.maximum(
        np.linalg.norm(centered, axis=1, keepdims=True), 1e-12
    )
    edges = nearest_edges(
        features=features,
        authors=authors,
        centered=centered,
        cross_only=cross_only,
    )
    pairs = sorted((i, j) for i, j in edges if i < j and (j, i) in edges)

    if not pairs:
        return np.arange(len(texts))

    labels = leidenalg.find_partition(
        igraph.Graph(n=len(texts), edges=pairs),
        leidenalg.ModularityVertexPartition,
        weights=[edges[key] for key in pairs],
        seed=42,
    )

    return np.array(labels.membership)


def nearest_edges(
    *,
    features,
    authors: np.ndarray,
    centered: np.ndarray,
    cross_only: bool,
) -> dict:
    edges = {}
    transpose = features.T.tocsr()

    # bound the temporary similarity matrix even on dense channels
    for start in range(0, len(authors), 128):
        block = (features[start : start + 128] @ transpose).tocsr()
        block.sort_indices()

        for row in range(block.shape[0]):
            i = start + row
            lo, hi = block.indptr[row : row + 2]
            cols = block.indices[lo:hi]
            valid = cols != i

            if cross_only:
                valid &= authors[cols] != authors[i]

            targets = cols[valid]
            cosine = np.einsum("j,ij->i", centered[i], centered[targets])
            weights = block.data[lo:hi][valid] * cosine

            for k in np.argsort(-weights, kind="stable")[:5]:
                if weights[k] > 0:
                    edges[i, int(targets[k])] = float(weights[k])

    return edges
