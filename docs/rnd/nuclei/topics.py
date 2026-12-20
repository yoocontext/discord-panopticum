"""Find cross-day seed pairs and score independent memberships."""

import re
from collections import Counter

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize
from variants import STYLE


def terms(*, text: str) -> set[str]:
    stop = set(
        "тебя тебе меня того этот этом если когда тогда такой такая "
        "просто надо можно сейчас сегодня вчера почему очень какой какая "
        "вообще тоже только даже будет было чтобы опять больше меньше "
        "знаю думаю ничего есть там мне это про уже как так "
        "реально блин всегда вроде типа короче потом".split()
    )
    words = re.findall(
        r"[^\W_]{3,}", re.sub(r"https?://\S+", "", text.casefold())
    )

    return {
        word
        for word in words
        if word not in stop and not any(re.search(p, word) for p in STYLE)
    }


def evidence(*, texts: list, matrix: np.ndarray) -> tuple:
    tokens = [terms(text=s) for s in texts]
    frequencies = Counter(w for row in tokens for w in row)
    n = len(texts)
    weights = np.array(
        [
            min(
                1.0,
                sum(np.log((n + 1) / (frequencies[w] + 1)) for w in sorted(row))
                / (2 * np.log(n + 1)),
            )
            for row in tokens
        ]
    )
    centered = normalize(matrix - matrix.mean(axis=0))
    semantic = centered @ centered.T
    lexical = np.zeros_like(semantic)
    if any(tokens):
        features = TfidfVectorizer(
            analyzer="char_wb", ngram_range=(3, 5)
        ).fit_transform([" ".join(sorted(row)) for row in tokens])
        lexical = (features @ features.T).toarray()

    affinity = 0.65 * semantic + 0.35 * lexical
    np.fill_diagonal(affinity, 0)

    return weights, affinity


def seeds(
    *, affinity: np.ndarray, weights: np.ndarray, mask: np.ndarray
) -> list:
    allowed = mask & (weights[:, None] >= 0.35) & (weights[None, :] >= 0.35)
    scores = np.where(allowed, affinity, -np.inf)
    top = np.argsort(-scores, kind="stable")[:, :3]
    near = np.zeros_like(mask)
    near[np.arange(len(weights))[:, None], top] = True
    i, j = np.nonzero(np.triu(near & near.T & (scores >= 0.20), 1))
    used = set()
    pairs = []

    for p in np.argsort(-scores[i, j], kind="stable"):
        a, b = i[p], j[p]
        if a in used or b in used:
            continue

        pairs.append((a, b))
        used.update((a, b))

    return pairs


def assign(
    *, pairs: list, affinity: np.ndarray, weights: np.ndarray
) -> np.ndarray:
    if not pairs:
        return np.zeros((len(weights), 0))

    left, right = np.array(pairs).T
    scores = (affinity[:, left] + affinity[:, right]) / 2
    scores[weights < 0.20] = 0
    scores[scores < 0.12] = 0
    # a seed always belongs to its own group, even on a cosine tie
    scores[left, np.arange(len(pairs))] = np.inf
    scores[right, np.arange(len(pairs))] = np.inf

    return scores


def strongest(*, scores: np.ndarray, limit: int) -> np.ndarray:
    selected = np.argsort(-scores, kind="stable")[:, :limit]
    keep = np.zeros_like(scores, dtype=bool)
    keep[np.arange(len(scores))[:, None], selected] = True

    return keep & (scores > 0)


def methods(
    *, texts: list, matrix: np.ndarray, mask: np.ndarray, labels: np.ndarray
) -> tuple:
    weights, affinity = evidence(texts=texts, matrix=matrix)
    pairs = seeds(affinity=affinity, weights=weights, mask=mask)
    scores = assign(pairs=pairs, affinity=affinity, weights=weights)
    base = labels[:, None] == np.unique(labels)[None, :]

    return {
        "compact": base,
        "weighted": base & (weights[:, None] >= 0.65),
        "seed": np.isposinf(scores),
        "one": strongest(scores=scores, limit=1),
        "two": strongest(scores=scores, limit=2),
    }, affinity
