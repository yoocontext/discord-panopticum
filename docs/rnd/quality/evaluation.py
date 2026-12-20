from collections import Counter
from pathlib import Path


def tally(*, grades: list) -> dict:
    counts = Counter(grades)

    return {grade: counts[grade] for grade in "TRNIX"}


def evaluate(
    *,
    groups: list,
    keys: list,
    signature: str,
) -> dict:
    header, *labels = Path("labels.txt").read_text().splitlines()

    if header != signature or set(labels) - set("TRNIX"):
        raise ValueError("Check corpus, review order and grades")

    grades = dict(zip(keys, labels, strict=True))
    report = {}

    for limit in (3, 6):
        methods = {}

        for method in ("baseline", "diversity", "specificity", "masked"):
            selections = []

            for a, group in enumerate(groups):
                ranking = sorted(group, key=lambda row: -row[1][method])
                selections.append(
                    [grades[a, core] for core, _ in ranking[:limit]]
                )

            methods[method] = {
                "total": tally(grades=sum(selections, [])),
                "topics_per_author": [row.count("T") for row in selections],
            }

        report[str(limit)] = methods

    agreement = []

    for a, group in enumerate(groups):
        diverse = sorted(group, key=lambda row: -row[1]["diversity"])[:6]
        masked = sorted(group, key=lambda row: -row[1]["masked"])[:6]
        keep = {core for core, _ in masked}
        agreement.append(
            [grades[a, core] for core, _ in diverse if core in keep]
        )

    possible = [
        sum(grades.get((a, core)) == "T" for core, _ in group)
        for a, group in enumerate(groups)
    ]

    return {
        "agreement": {
            "total": tally(grades=sum(agreement, [])),
            "shown": list(map(len, agreement)),
            "topics": [row.count("T") for row in agreement],
        },
        "reviewed_topics_per_author": possible,
        "available": [len(group) for group in groups],
        "reviewed": tally(grades=labels),
        "top": report,
    }
