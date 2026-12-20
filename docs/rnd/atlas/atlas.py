import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from bench import embeddings
from language import remove_names
from nuclei_groups import groups, robustness
from ranking import rank
from report import render
from scipy.linalg import orthogonal_procrustes
from sklearn.decomposition import PCA


def corpus():
    rows = []
    for block in Path("fiction.txt").read_text().strip().split("\n\n"):
        header, *lines = block.splitlines()
        server, author = header.split()
        for line in lines:
            day, labels, text = line.split(" ", 2)
            date = f"2026-0{day[0]}-{day[1:]}"
            rows.append(
                dict(
                    id=f"{author}-{day}",
                    server=server,
                    author=author,
                    date=date,
                    text=text,
                    topics=[] if labels == "-" else labels.split(","),
                    version=1,
                )
            )
    assert len({r["id"] for r in rows}) == len(rows)
    return sorted(rows, key=lambda r: r["date"])


def evaluate(*, rows, members, core):
    labels = [set(row["topics"]) for row in rows]
    common = set.intersection(*(labels[i] for i in core))
    candidates = set.union(*(labels[i] for i in members))
    hits = {t: sum(t in labels[i] for i in members) for t in candidates}
    topic = max(sorted(hits), key=hits.get, default=None)
    return dict(
        correct=bool(common),
        topic=topic,
        hits=hits.get(topic, 0),
        total=sum(topic in s for s in labels),
    )


def layout(*, matrix, ids, previous):
    xy = (
        PCA(n_components=2, svd_solver="full").fit_transform(matrix)
        if len(ids) > 1
        else np.zeros((len(ids), 2))
    )
    shared = [i for i, k in enumerate(ids) if k in previous]
    if len(shared) >= 2:
        old = np.array([previous[ids[i]] for i in shared])
        center = xy[shared].mean(axis=0)
        rot, _ = orthogonal_procrustes(
            xy[shared] - center, old - old.mean(axis=0)
        )
        xy = (xy - center) @ rot + old.mean(axis=0)
    return dict(zip(ids, xy.round(6).tolist(), strict=True))


def changes(*, before, after):
    links = [
        (a["id"], b["id"])
        for a in before
        for b in after
        if len(set(a["members"]) & set(b["members"])) >= 2
    ]
    successors = {
        a["id"]: [v for u, v in links if u == a["id"]] for a in before
    }
    parents = {b["id"]: [u for u, v in links if v == b["id"]] for b in after}
    return dict(
        new=[k for k, v in parents.items() if not v],
        gone=[k for k, v in successors.items() if not v],
        split={k: v for k, v in successors.items() if len(v) > 1},
        merged={k: v for k, v in parents.items() if len(v) > 1},
        links=links,
    )


def snapshot(*, rows, texts, matrix, previous, seed):
    ids = [r["id"] for r in rows]
    stamps = np.array(
        [
            datetime.fromisoformat(r["date"]).replace(tzinfo=UTC).timestamp()
            for r in rows
        ]
    )
    ranked = groups(texts=texts, matrix=matrix, stamps=stamps)
    if ranked:
        baseline, _ = rank(texts=texts, matrix=matrix, stamps=stamps)
        assert [(core, s) for s, _, core, _ in ranked] == baseline
    trials = robustness(
        texts=texts, matrix=matrix, stamps=stamps, seed=seed, ranked=ranked
    )
    clusters = []
    for n, ((score, _, core, members), counts) in enumerate(
        zip(ranked, trials, strict=True), 1
    ):
        clusters.append(
            dict(
                id=n,
                score=round(float(score), 6),
                core=[ids[i] for i in core],
                members=[ids[i] for i in members],
                recovery=counts,
                **evaluate(rows=rows, core=core, members=members),
            )
        )
    singles = sorted(set(ids).difference(*(c["members"] for c in clusters)))
    return dict(
        seed=seed,
        points=layout(
            matrix=matrix, ids=ids, previous=previous.get("points", {})
        ),
        clusters=clusters,
        singles=singles,
        delta=changes(before=previous.get("clusters", []), after=clusters)
        if previous
        else None,
    )


def runs(*, rows, texts, matrix):
    result = []
    for server in sorted({r["server"] for r in rows}):
        authors = sorted({r["author"] for r in rows if r["server"] == server})
        for author in [None, *authors]:
            previous = {}
            for start, end in [
                ("01-01", "01-15"),
                ("01-01", "03-01"),
                ("02-01", "04-01"),
                ("01-01", "04-01"),
            ]:
                ix = [
                    i
                    for i, r in enumerate(rows)
                    if r["server"] == server
                    and (not author or r["author"] == author)
                    and start <= r["date"][5:] < end
                ]
                sample = dict(
                    rows=[rows[i] for i in ix],
                    texts=[texts[i] for i in ix],
                    matrix=matrix[ix],
                    previous=previous,
                    seed=2700 + len(result),
                )
                data = snapshot(**sample)
                assert data == snapshot(**sample)
                result.append(
                    dict(
                        server=server,
                        author=author,
                        start="2026-" + start,
                        end="2026-" + end,
                        **data,
                    )
                )
                previous = data
    return result


def main():
    rows = corpus()
    names = {r["author"].casefold() for r in rows}
    texts = [remove_names(text=r["text"], names=names) for r in rows]
    matrix = embeddings(texts=texts, cache=None)
    assert matrix.shape == (len(rows), 768)
    data = dict(
        time=datetime.now(UTC).isoformat(),
        corpus=hashlib.sha256(Path("fiction.txt").read_bytes()).hexdigest(),
        profile=(
            "EmbeddingGemma 2 f9972ac / 768 / title: none | text: / 128 / MPS"
        ),
        algorithm=(
            "atlas-v1 · 26/28 · HDBSCAN(3,2) · evidence-v1 "
            "· PCA2+Procrustes-v1 · one-message-v1"
        ),
        rows=rows,
        runs=runs(rows=rows, texts=texts, matrix=matrix),
    )
    target = Path("snapshots") / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target.mkdir(parents=True)
    (target / "snapshot.json").write_text(json.dumps(data, ensure_ascii=False))
    render(folder=target)
    print(target / "index.html")


if __name__ == "__main__":
    main()
