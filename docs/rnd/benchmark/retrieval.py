"""Known-item retrieval with the same five visible slots for each method."""

import math
import re
from collections import Counter

import numpy as np
from hybrid import (
    fuse,
    lexical,
)


def documents(
    *,
    pool: dict,
) -> tuple[dict, dict]:
    plain = {}
    contextual = {}

    for key, group in pool.items():
        seen = {}

        for i, msg in enumerate(group, 1):
            index = (key, i)

            if not msg.text:
                continue

            previous = seen.get(msg.parent)

            if not msg.parent and i > 1 and msg.time - group[i - 2].time <= 120:
                previous = group[i - 2].text

            plain[index] = msg.text
            contextual[index] = (previous + "\n" if previous else "") + msg.text
            seen[msg.key] = msg.text

    return plain, contextual


def trigrams(
    *,
    text: str,
) -> set[str]:
    words = re.findall(r"\w+", text.casefold().replace("ё", "е"))

    return {(" " + w + " ")[i : i + 3] for w in words for i in range(len(w))}


def char_scores(
    *,
    docs: dict,
    queries: list,
) -> np.ndarray:
    grams = [trigrams(text=s) for s in docs.values()]
    counts = Counter(g for row in grams for g in row)
    weights = {
        g: math.log((1 + len(docs)) / (1 + n)) ** 2 for g, n in counts.items()
    }
    norm = [math.sqrt(math.fsum(weights[g] for g in row)) or 1 for row in grams]
    scores = []

    for q in queries:
        query = trigrams(text=q["query"])
        size = math.sqrt(math.fsum(weights.get(g, 0) for g in query)) or 1

        scores.append(
            [
                math.fsum(weights[g] for g in query & row) / (size * n)
                for row, n in zip(grams, norm, strict=True)
            ]
        )

    return np.array(scores)


def semantic(
    *,
    plain: dict,
    contextual: dict,
    queries: list,
    model,
    device: str,
) -> tuple:
    from local_model import encode

    prefix = "title: none | text: "
    questions = ["task: search result | query: " + q["query"] for q in queries]
    inputs = {prefix + s for docs in (plain, contextual) for s in docs.values()}

    vectors = encode(
        texts=inputs.union(questions),
        prefix="",
        model=model,
        device=device,
        max_length=128,
    )

    queries_matrix = np.stack([vectors[q] for q in questions])
    matrix = np.stack([vectors[prefix + s] for s in plain.values()])
    pairs = np.stack([vectors[prefix + s] for s in contextual.values()])

    return (
        queries_matrix @ matrix.T,
        queries_matrix @ pairs.T,
        dict(zip(plain, matrix, strict=True)),
    )


def head(
    *,
    scores: np.ndarray,
) -> np.ndarray:
    floor = np.partition(scores, -100)[-100]

    return np.maximum(scores - floor, 0) / max(
        float(scores.max() - floor), 1e-8
    )


def ranking(
    *,
    keys: list,
    scores: np.ndarray,
) -> list:
    return [
        keys[i] for i in np.argsort(-scores, kind="stable") if scores[i] > 0
    ]


def methods(
    *,
    keys: list,
    dense: np.ndarray,
    pairs: np.ndarray,
    chars: np.ndarray,
    fts: list,
) -> dict:
    direct = ranking(
        keys=keys,
        scores=dense + 2,
    )
    both = ranking(
        keys=keys,
        scores=pairs + 2,
    )
    fuzzy = ranking(
        keys=keys,
        scores=chars,
    )
    base = head(scores=dense)
    context = head(scores=pairs)
    spelling = head(scores=chars)
    blend = base + 0.5 * spelling
    blend_context = blend + 0.5 * context
    keyword = {key: 1 / (1 + i / 5) for i, key in enumerate(fts)}
    boost = np.array([keyword.get(k, 0) for k in keys])

    return {
        "fts": fts,
        "message": direct,
        "previous": both,
        "trigrams": fuzzy,
        "rrf": fuse(lists=[direct, fts]),
        "rrf3": fuse(lists=[direct, fts, both]),
        "lexical_boost": ranking(
            keys=keys,
            scores=base + 0.35 * boost,
        ),
        "spelling": ranking(
            keys=keys,
            scores=blend,
        ),
        "context": ranking(
            keys=keys,
            scores=base + 0.5 * context,
        ),
        "mix": ranking(
            keys=keys,
            scores=blend_context,
        ),
        "mix_fts": ranking(
            keys=keys,
            scores=blend_context + 0.25 * boost,
        ),
    }


def preview(
    *,
    pool: dict,
    order: list,
    limit: int,
) -> list:
    visible = []

    for key, pos in order[:limit]:
        group = pool[key]
        source = group[pos - 1]
        visible.append((key, pos))
        replies = [
            (key, j)
            for j, m in enumerate(group, 1)
            if m.text and m.parent == source.key
        ]

        if replies:
            visible.append(replies[0])

        elif pos < len(group):
            following = group[pos]

            if (
                following.text
                and not following.parent
                and following.time - source.time <= 120
            ):
                visible.append((key, pos + 1))

    return list(dict.fromkeys(visible + order))


def evaluate(
    *,
    pool: dict,
    queries: list,
    model,
    device: str,
    socket,
) -> tuple:
    plain, contextual = documents(pool=pool)
    dense, pairs, vectors = semantic(
        plain=plain,
        contextual=contextual,
        queries=queries,
        model=model,
        device=device,
    )
    chars = char_scores(
        docs=plain,
        queries=queries,
    )
    fts = lexical(
        socket=socket,
        queries=queries,
        docs={(k,): s for k, s in plain.items()},
    )
    rows = []

    for i, q in enumerate(queries):
        lists = methods(
            keys=list(plain),
            dense=dense[i],
            pairs=pairs[i],
            chars=chars[i],
            fts=fts[i],
        )
        for name in ("message", "lexical_boost", "context"):
            lists[name + "_preview"] = preview(
                pool=pool,
                order=lists[name],
                limit=2,
            )

        targets = {(q["window"], int(pos)) for pos in q["targets"].split(",")}

        ranks = {
            name: next(
                (j for j, k in enumerate(order[:100], 1) if k in targets), None
            )
            for name, order in lists.items()
        }

        rows.append({"kind": q["kind"], "ranks": ranks})

    return rows, vectors
