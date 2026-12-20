"""Rank triangles while keeping a single source per selected fragment."""

from collections import Counter

import numpy as np
from topics import evidence, terms


def concepts(*, texts: list, owners: np.ndarray) -> list:
    fillers = set(
        "когда тогда почему такой такая какой какая очень может сейчас "
        "сегодня только будет этого который потому можно ничего всегда "
        "просто больше нужно вообще чтобы вроде делал делать могу хотел "
        "пойти меня тебя если".split()
    )
    stems = [
        {
            w[:4]
            for w in terms(text=text)
            if w.isalpha() and len(w) >= 4 and w not in fillers
        }
        for text in texts
    ]
    freq = Counter(
        stem
        for _, stem in {
            (i, s) for i, row in zip(owners, stems, strict=True) for s in row
        }
    )
    valid = {
        s for s, n in freq.items() if 3 <= n <= max(3, len(set(owners)) // 10)
    }

    return [row & valid for row in stems]


def select(
    *,
    scores: np.ndarray,
    mask: np.ndarray,
    owners: np.ndarray,
    keys: list | None,
) -> list:
    left, right = np.nonzero(np.triu(mask, 1))
    seen = np.zeros_like(mask)
    used = set()
    rows = []

    for index in np.argsort(-scores[left, right], kind="stable"):
        a, b = left[index], right[index]
        if owners[a] in used or owners[b] in used:
            continue

        common = np.flatnonzero(seen[a] & seen[b])
        if keys is not None:
            shared = keys[a] & keys[b]
            if not shared:
                continue

            common = np.array(
                [p for p in common if keys[p] & shared], dtype=int
            )

        if len(common):
            c = common[np.argmax(scores[a, common] + scores[b, common])]
            triple = tuple(sorted(owners[[a, b, c]]))
            rows.append(triple)
            used.update(triple)
            seen[:, np.isin(owners, triple)] = False
            if len(rows) == 5:
                break
        else:
            seen[a, b] = seen[b, a] = True

    return rows


def propose(
    *, parts: list, vectors: dict, mask: np.ndarray, anchor: bool
) -> dict:
    entries = [(i, p) for i, row in enumerate(parts) for p in row if p]
    owners = np.array([i for i, _ in entries])
    texts = [p for _, p in entries]
    matrix = np.stack([vectors[p] for p in texts])
    _, scores = evidence(texts=texts, matrix=matrix)
    allowed = mask[np.ix_(owners, owners)]
    allowed &= np.array([len(p.split()) >= 2 for p in texts])[:, None]
    allowed &= allowed.T.copy()
    folded = np.array([p.casefold() for p in texts])
    allowed &= folded[:, None] != folded[None, :]
    kwargs = dict(scores=scores, mask=allowed, owners=owners)
    result = {"free": select(**kwargs, keys=None)}
    if anchor:
        result["anchor"] = select(
            **kwargs, keys=concepts(texts=texts, owners=owners)
        )

    return result
