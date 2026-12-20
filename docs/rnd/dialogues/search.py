"""Compare representations at a fixed budget of five source messages."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from corpus import Message
from grouping import (
    components,
    continues,
)
from hybrid import (
    fuse,
    lexical,
)
from local_model import encode
from windows import samples


def unit_ids(
    *,
    messages: list[Message],
    mode: str,
) -> list[int]:
    if mode == "message":
        return list(range(len(messages)))

    if mode != "utterance":
        return components(
            messages=messages,
            method=mode,
        )

    ids = [0]

    for index in range(1, len(messages)):
        join = continues(
            previous=messages[index - 1],
            current=messages[index],
            seconds=30,
            guard=True,
        )

        ids.append(ids[-1] if join else index)

    return ids


def documents(
    *,
    groups: dict,
    mode: str,
) -> dict:
    parts = defaultdict(list)

    for name, messages in groups.items():
        ids = unit_ids(
            messages=messages,
            mode=mode,
        )

        for pos, unit in enumerate(ids, 1):
            parts[name, unit].append((name, pos))

    return {
        tuple(members): "\n".join(groups[w][i - 1].text for w, i in members)
        for members in parts.values()
    }


def order(
    *,
    docs: dict,
    query: str,
    vectors: dict,
) -> list:
    matrix = np.stack(
        [vectors["title: none | text: " + s] for s in docs.values()]
    )
    scores = matrix @ vectors["task: search result | query: " + query]
    keys = list(docs)

    return [
        item
        for index in np.argsort(-scores, kind="stable")
        for item in keys[index]
    ]


def evaluate(
    *,
    queries: list,
    representations: dict,
    keywords: list,
    vectors: dict,
) -> dict:
    scores = defaultdict(list)

    for row, sparse in zip(queries, keywords, strict=True):
        results = {"fts": sparse}
        targets = {(row["window"], int(t)) for t in row["targets"].split(",")}

        for name, docs in representations.items():
            ranked = order(
                docs=docs,
                query=row["query"],
                vectors=vectors,
            )

            assert len(ranked) == len(set(ranked)) == 384
            results[name] = ranked

        results["rrf_text"] = fuse(lists=[results["message"], sparse])
        results["rrf_both"] = fuse(
            lists=[results["message"], results["utterance"], sparse],
        )

        for name, ranked in results.items():
            first = next(
                (i for i, key in enumerate(ranked, 1) if key in targets),
                None,
            )
            scores[name].append(first)

    return {
        name: {
            "first_hit_ranks": ranks,
            "hit1": sum(r == 1 for r in ranks),
            "hit5": sum(r is not None and r <= 5 for r in ranks),
            "mrr": sum(1 / r for r in ranks if r is not None) / len(ranks),
        }
        for name, ranks in scores.items()
    }


def run(
    *,
    old: Path,
    new: Path,
    model: Path,
    socket: Path,
    device: str,
    max_length: int,
) -> dict:
    groups = dict(
        samples(
            old=old,
            new=new,
        )
    )
    file = Path(__file__).with_name("queries.tsv")

    with file.open() as stream:
        queries = list(csv.DictReader(stream, delimiter="\t"))

    modes = ("message", "utterance", "turn30", "gap120")
    docs = {
        name: documents(
            groups=groups,
            mode=name,
        )
        for name in modes
    }
    texts = {"task: search result | query: " + q["query"] for q in queries}

    for items in docs.values():
        texts.update("title: none | text: " + s for s in items.values())

    vectors = encode(
        texts=texts,
        model=model,
        device=device,
        prefix="",
        max_length=max_length,
    )

    return evaluate(
        queries=queries,
        representations=docs,
        keywords=lexical(
            socket=socket,
            queries=queries,
            docs=docs["message"],
        ),
        vectors=vectors,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("old", type=Path)
    cli.add_argument("new", type=Path)
    cli.add_argument("model", type=Path)
    cli.add_argument("socket", type=Path)
    cli.add_argument("--device", default="cpu")
    cli.add_argument(
        "--max-length",
        type=int,
        default=96,
    )
    print(json.dumps(run(**vars(cli.parse_args())), indent=2))
