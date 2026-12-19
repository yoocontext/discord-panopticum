"""Freeze manual assessments on anonymized positions and check every ranking."""

from pathlib import Path

from study import digest


def review_order(
    *,
    additions: dict,
    guided: dict,
) -> list:
    rows = []

    for core in sorted(additions, key=lambda x: digest(value=x)):
        a, ix = core
        extra = sorted(
            additions[core]["top"], key=lambda i: digest(value=(core, i))
        )
        rows.append((a, ix, extra))

    for (a, topic), ix in sorted(guided.items()):
        rows.append((a, topic, ix))

    return rows


def annotate(
    *,
    rows: list,
    texts: list,
    review: bool,
) -> dict:
    signature = digest(value=(texts, rows))

    if review:
        print(signature)

        for n, (a, core, extra) in enumerate(rows):
            title = (
                core
                if isinstance(core, str)
                else " | ".join(texts[a][i][:72] for i in core)
            )
            candidates = " | ".join(texts[a][i][:55] for i in extra)
            print(n, (title + " >>> " + candidates).replace("\n", " "))

        return {}

    header, *lines = Path("labels.txt").read_text().splitlines()

    if signature != header:
        raise ValueError("Review order changed")

    grades = {}

    for (a, core, extra), line in zip(rows, lines, strict=True):
        label, *bits = line.split()[-1]
        hits = dict(zip(extra, map(int, bits), strict=True))

        if label not in ("T", "R", "X", "Q") or set(hits.values()) - {0, 1}:
            raise ValueError(line)

        if (label == "Q") != isinstance(core, str) or (
            label == "X" and any(hits.values())
        ):
            raise ValueError(line)

        grades[a, core] = (label, hits)

    return grades


def summarize(
    *,
    keys: list,
    grades: dict,
    additions: dict,
) -> dict:
    result = {
        "cores": len(keys),
        "themes": sum(grades[k][0] == "T" for k in keys),
        "routines": sum(grades[k][0] == "R" for k in keys),
    }

    for mode in ("top", "moderate", "strict"):
        total = correct = clean = extended = 0

        valid_total = 0
        thematic = thematic_hits = 0

        for k in keys:
            label, hits = grades[k]
            ix = additions[k][mode]
            count = sum(hits[i] for i in ix)
            if label == "T":
                thematic += len(ix)
                thematic_hits += count

            if label in ("T", "R"):
                valid_total += len(ix)

            total += len(ix)
            correct += count
            extended += bool(ix)
            clean += bool(ix) and label in ("T", "R") and count == len(ix)

        result[mode] = {
            "hits": correct,
            "extra": total - correct,
            "valid_core_candidates": valid_total,
            "thematic_candidates": thematic,
            "thematic_hits": thematic_hits,
            "extended": extended,
            "clean_extensions": clean,
        }

    return result
