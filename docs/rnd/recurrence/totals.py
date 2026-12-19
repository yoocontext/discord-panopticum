"""Average F1 by topic, preserving counts of repeated anchor queries."""

from statistics import mean


def summarize(
    *,
    panels: list,
) -> dict:
    topics = [t for panel in panels for t in panel["topics"].values()]
    result = {}

    for mode in ("clusters", "anchored", "retrieval"):
        rows = [topic[mode] for topic in topics]

        if mode == "retrieval":
            rows = [row["methods"] for row in rows]

        result[mode] = {}

        for method in rows[0]:
            counts = {
                key: sum(row[method][key] for row in rows)
                for key in ("hits", "extra", "missed")
            }

            hits = counts["hits"]
            result[mode][method] = {
                **counts,
                "micro_precision": round(
                    hits / max(1, hits + counts["extra"]), 4
                ),
                "micro_recall": round(
                    hits / max(1, hits + counts["missed"]), 4
                ),
                "macro_f1": round(mean(row[method]["f1"] for row in rows), 4),
            }

    return result
