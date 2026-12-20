from itertools import combinations
from pathlib import Path

import bench
import numpy as np
from language import aliases, remove_names
from nuclei_groups import groups
from panels import histories, select
from repeat import unique
from sample import inputs
from study import digest


def sample_topics():
    panels = select(histories_data=histories())
    header, *rows = Path("../recurrence/labels.txt").read_text().splitlines()
    if digest(value=panels) != header:
        raise ValueError("Panel changed")
    names = aliases()
    data = []
    for a, panel in enumerate(panels):
        texts = inputs(data=panel)
        stamps = np.array([t[0][0].time for t in panel])
        labels = {}
        for row in rows:
            author, name, *indices = row.split()
            if int(author) == a:
                labels[name] = set(map(int, indices))
        for i in unique(texts=texts, stamps=stamps):
            data.append(
                (
                    a,
                    stamps[i],
                    remove_names(text=texts[i], names=names) or " ",
                    {name for name, ix in labels.items() if i in ix},
                )
            )
    return data


def partitions(*, data, matrix, pooled):
    clusters = []
    for a in [None] if pooled else range(3):
        ix = [i for i, row in enumerate(data) if a is None or row[0] == a]
        ix.sort(key=lambda i: data[i][1])
        ranked = groups(
            texts=[data[i][2] for i in ix],
            matrix=matrix[ix],
            stamps=np.array([data[i][1] for i in ix]),
        )
        clusters.extend({ix[i] for i in members} for _, _, _, members in ranked)
    return clusters


def evaluate(*, data, clusters):
    topics = {(a, name) for a, _, _, names in data for name in names}
    sizes = []
    for author, name in sorted(topics):
        gold = {
            i
            for i, (a, _, _, names) in enumerate(data)
            if author == a and name in names
        }
        sizes.append(
            (len(gold), max((len(gold & c) for c in clusters), default=0))
        )
    together = {
        tuple(sorted(pair)) for c in clusters for pair in combinations(c, 2)
    }
    marked = [i for i, row in enumerate(data) if row[3]]
    comparable = {
        (i, j)
        for i, j in combinations(range(len(data)), 2)
        if data[i][0] == data[j][0]
    }
    gold_pairs = {(i, j) for i, j in comparable if data[i][3] & data[j][3]}
    return dict(
        groups=len(clusters),
        assigned=sum(map(len, clusters)),
        marked=len(marked),
        marked_assigned=len(set(marked) & set().union(*clusters)),
        labels=sum(x for x, _ in sizes),
        best_overlap=sum(y for _, y in sizes),
        pairs_with_label=sum(
            bool(data[i][3] or data[j][3]) for i, j in comparable & together
        ),
        pairs_found=len(gold_pairs & together),
        pairs_returned=len(comparable & together),
        pairs_expected=len(gold_pairs),
    )


def recurrence():
    data = sample_topics()
    matrix = bench.embeddings(texts=[row[2] for row in data], cache=None)
    return dict(
        turns=len(data),
        **{
            mode: evaluate(
                data=data,
                clusters=partitions(
                    data=data, matrix=matrix, pooled=mode == "pooled"
                ),
            )
            for mode in ("independent", "pooled")
        },
    )
