"""Require lexical support for locally strong semantic edges."""

import re

import numpy as np
from adaptive import detect
from sample import inputs
from sklearn.feature_extraction.text import TfidfVectorizer


def partition(
    *,
    data: list,
    matrix: np.ndarray,
) -> np.ndarray:
    texts = [
        " ".join(re.findall(r"[^\W_]{4,}", text.casefold()))
        for text in inputs(data=data)
    ]

    if not any(texts):
        return np.arange(len(data))

    words = TfidfVectorizer(sublinear_tf=True).fit_transform(texts)

    fragments = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(4, 5),
        sublinear_tf=True,
    ).fit_transform(texts)

    lexical = ((words @ words.T + fragments @ fragments.T) / 2).toarray()
    semantic = matrix @ matrix.T
    np.fill_diagonal(semantic, np.nan)
    mean = np.nanmean(semantic, axis=1, keepdims=True)
    spread = np.nanstd(semantic, axis=1, keepdims=True)
    z = (semantic - mean) / np.maximum(spread, 1e-12)

    # require both endpoints to see an unusually similar neighbor
    scores = np.maximum(np.minimum(z, z.T) - 1, 0) * lexical
    np.fill_diagonal(scores, 0)
    nearest = np.argsort(-scores, kind="stable")[:, :3]
    edges = np.zeros_like(scores, dtype=bool)
    edges[np.arange(len(data))[:, None], nearest] = True

    return detect(
        weights=np.where(edges & edges.T, scores, 0),
        seed=42,
    )
