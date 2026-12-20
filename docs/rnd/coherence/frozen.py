"""Measure co-membership on reviewed pairs irrespective of their proposer."""

from collections import Counter

from sample import inputs
from scoring import cohorts


def membership(
    *,
    data: list,
    partitions: list,
    scores: dict,
) -> dict:
    wanted = {}

    for pair, score in scores.items():
        key = frozenset(pair)

        if wanted.setdefault(key, score) != score:
            raise ValueError("Inconsistent grades for a reversed pair")

    matches = {}

    for indices, labels in zip(cohorts(data=data), partitions, strict=True):
        texts = inputs(data=[data[i] for i in indices])
        stamps = [data[i][0][0].time for i in indices]

        for i, a in enumerate(texts):
            for j in range(i):
                if stamps[i] - stamps[j] < 86400:
                    continue

                key = frozenset((a, texts[j]))

                if key not in wanted:
                    continue

                # repeated text may refer to different turns
                if key in matches:
                    matches[key] = None
                    continue

                links = {
                    k: v[i] == v[j] if v.ndim == 1 else bool(v[i] @ v[j])
                    for k, v in labels.items()
                }
                links["supported"] = links["lexical"] and links["compact"]
                matches[key] = links

    accepted = {k: v for k, v in matches.items() if v is not None}
    result = {"total": Counter(wanted[k] for k in accepted)}

    for method in [*partitions[0], "supported"]:
        result[method] = Counter(
            wanted[k] for k, labels in accepted.items() if labels[method]
        )

    return result
