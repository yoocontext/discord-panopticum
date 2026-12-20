import json
import sys
from itertools import combinations
from pathlib import Path
from statistics import mean


def summary(*, samples):
    groups = [g for s in samples for g in s["clusters"]]
    shown = [s["clusters"][0] for s in samples if s["clusters"]]
    recovery = [
        sum(col) for col in zip(*(g["recovery"] for g in groups), strict=True)
    ]
    return dict(
        samples=len(samples),
        empty=len(samples) - len(shown),
        wrong_first=sum(not g["correct"] for g in shown),
        groups=len(groups),
        wrong_core=sum(not g["correct"] for g in groups),
        precision=round(mean(g["hits"] / len(g["members"]) for g in groups), 4)
        if groups
        else None,
        recall=round(
            mean(g["hits"] / g["total"] if g["total"] else 0 for g in groups), 4
        )
        if groups
        else None,
        recovery=recovery,
    )


def validate(*, data):
    rows = {r["id"]: r for r in data["rows"]}
    assert len(rows) == len(data["rows"])
    for run in data["runs"]:
        expected = {
            k
            for k, r in rows.items()
            if r["server"] == run["server"]
            and (not run["author"] or r["author"] == run["author"])
            and run["start"] <= r["date"] < run["end"]
        }
        seen = list(run["singles"])
        for g in run["clusters"]:
            assert len(set(g["core"])) == 3 and set(g["core"]) <= set(
                g["members"]
            )
            assert 0 <= g["hits"] <= g["total"]
            seen.extend(g["members"])
        assert expected == set(run["points"]) == set(seen)
        assert len(seen) == len(expected)


def pairs(*, run, scope):
    return {
        tuple(sorted(pair))
        for group in run["clusters"]
        for pair in combinations(scope.intersection(group["members"]), 2)
    }


def compare(*, samples, rows):
    totals = {"independent": [0, 0, 0], "projected": [0, 0, 0]}
    servers = {r["server"]: r for r in samples if not r["author"]}
    for author in samples:
        if not author["author"]:
            continue
        scope = set(author["points"])
        gold = {
            pair
            for pair in combinations(sorted(scope), 2)
            if set(rows[pair[0]]["topics"]).intersection(
                rows[pair[1]]["topics"]
            )
        }
        for name, run in [
            ("independent", author),
            ("projected", servers[author["server"]]),
        ]:
            found = pairs(run=run, scope=scope)
            totals[name][0] += len(gold & found)
            totals[name][1] += len(found)
            totals[name][2] += len(gold)
    return totals


def render(*, folder):
    raw = (folder / "snapshot.json").read_text()
    data = json.loads(raw)
    validate(data=data)
    template = Path(__file__).with_name("report.html").read_text()
    (folder / "index.html").write_text(
        template.replace("__SNAPSHOT__", raw.replace("<", "\\u003c"))
    )
    runs = data["runs"]
    metrics = {}
    for start, end in dict.fromkeys((r["start"], r["end"]) for r in runs):
        metrics[f"{start}/{end}/pairs"] = compare(
            samples=[r for r in runs if (r["start"], r["end"]) == (start, end)],
            rows={r["id"]: r for r in data["rows"]},
        )
        for kind in ("author", "server"):
            samples = [
                r
                for r in runs
                if (r["start"], r["end"]) == (start, end)
                and bool(r["author"]) == (kind == "author")
            ]
            metrics[f"{start}/{end}/{kind}"] = summary(samples=samples)
    output = json.dumps(metrics, ensure_ascii=False, indent=2)
    (folder / "results.json").write_text(output + "\n")
    print(output)


if __name__ == "__main__":
    render(folder=Path(sys.argv[1]))
