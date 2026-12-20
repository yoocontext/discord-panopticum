from datetime import date, timedelta
from typing import Any

from modules.intelligence.application.api import (
    AnalyticsRs,
    Overview,
    TopicMonth,
    Transition,
)


def coverage(*, result: AnalyticsRs, window: Overview) -> dict[date, str]:
    states: dict[date, str] = {}

    for row in result.days:
        month = row.day.replace(day=1)
        end = (month + timedelta(days=32)).replace(day=1)
        partial = (
            month < window.first
            or end > window.last + timedelta(days=1)
            or end > result.now.date()
        )

        if partial or row.day in window.edges or states.get(month) == "partial":
            states[month] = "partial"

        elif row.gap or not row.synced:
            states[month] = "gap"

        else:
            states.setdefault(month, "complete")

    return states


def rounded(*, value: float | None) -> float | None:
    return round(value, 6) if value is not None else None


def relation(
    *, edge: Transition, origin: date, states: dict[date, str]
) -> dict[str, Any]:
    start, end = sorted([origin, edge.month])
    complete = all(
        state == "complete"
        for month, state in states.items()
        if start <= month <= end
    )

    return dict(
        month=str(edge.month),
        topic_id=str(edge.topic),
        kind=edge.kind if complete else "uncertain",
        distance=rounded(value=edge.distance) if complete else None,
        observed_distance=rounded(value=edge.distance)
        if states[start] != "partial" and states[end] != "partial"
        else None,
    )


def share(*, row: TopicMonth, state: str) -> float | None:
    if state != "complete" or not row.total:
        return None

    return row.turns / row.total


def timeline(
    *,
    rows: list[TopicMonth],
    states: dict[date, str],
    direction: bool = False,
) -> list[dict[str, Any]]:
    history: list[dict[str, Any]] = []
    previous = None

    for row in rows:
        state = states[row.month]
        current = share(row=row, state=state)
        change = (
            100 * (current - previous)
            if current is not None and previous is not None
            else None
        )
        previous = current
        complete = state == "complete"
        parents = [
            relation(
                edge=p,
                origin=row.month,
                states=states,
            )
            for p in row.parents
        ]
        children = [
            relation(
                edge=c,
                origin=row.month,
                states=states,
            )
            for c in row.children
        ]
        same = next(
            (p for p in parents if p["topic_id"] == str(row.topic)), None
        )
        history.append(
            dict(
                month=str(row.month),
                revision=row.revision,
                published_at=row.published_at.isoformat(),
                coverage=state,
                turns=row.turns if state != "partial" else None,
                total_turns=row.total if state != "partial" else None,
                noise_turns=row.noise if state != "partial" else None,
                indexed_turns=row.covered if state != "partial" else None,
                active_days=row.days if state != "partial" else None,
                topic_indexed=row.indexed if state != "partial" else None,
                indexed_days=row.samples if state != "partial" else None,
                observed_share=rounded(value=row.turns / row.total)
                if state != "partial" and row.total
                else None,
                share=rounded(value=current),
                change_pp=rounded(value=change),
                spread=rounded(value=row.spread) if complete else None,
                day_spread=rounded(value=row.day_spread) if complete else None,
                distance=same["distance"] if same else None,
                parents=parents,
                children=children,
            )
        )

    if direction:
        _direction_events(history=history, rows=rows)

    return history


def trends(
    *, result: AnalyticsRs, window: Overview, topics: list[dict[str, Any]]
) -> None:
    if not result.months:
        return

    states = coverage(result=result, window=window)

    for topic in topics:
        rows = [r for r in result.months if str(r.topic) == topic["topic_id"]]
        months = timeline(rows=rows, states=states)
        topic.update(
            change_pp_by_bucket=[m["change_pp"] for m in months],
            distance_by_bucket=[m["distance"] for m in months],
            events=[
                dict(month=m["month"], kind=kind)
                for m in months
                for kind in sorted(
                    {
                        p["kind"]
                        for p in m["parents"]
                        if p["kind"] not in ("continuation", "uncertain")
                    }
                )
            ],
        )


def compare(*, result: AnalyticsRs, data: dict[str, Any]) -> None:
    baseline = result.baseline
    assert baseline
    data["baseline"] = dict(
        start=baseline.period.start.isoformat(),
        end=baseline.period.end.isoformat(),
        turns=baseline.turns,
        comparable=baseline.complete
        and bool(baseline.turns)
        and bool(data["turns"]),
    )

    for topic in data["top_topics"]:
        count = baseline.volume.get(int(topic["topic_id"]), 0)
        before = count / baseline.turns if baseline.turns else None
        current = topic["turns"] / data["turns"]
        topic.update(
            previous_turns=count if baseline.turns is not None else None,
            previous_share=rounded(value=before),
            change_pp=rounded(value=100 * (current - before))
            if before is not None and baseline.complete
            else None,
        )


def _direction_events(
    *,
    history: list[dict[str, Any]],
    rows: list[TopicMonth],
) -> None:
    seen = False

    for item, row in zip(history, rows, strict=True):
        for key in ("active_days", "indexed_days", "spread", "day_spread"):
            item.pop(key)

        item["direction_indexed"] = item.pop("topic_indexed")
        item["topic_ids"] = (
            [str(t) for t in row.members]
            if item["coverage"] != "partial"
            else None
        )
        events: set[str] = set()

        for edge in item["parents"] + item["children"]:
            edge["direction_id"] = edge.pop("topic_id")

            if edge["kind"] in {"split", "merge", "split_merge"}:
                events.add(edge["kind"])

        change = item["change_pp"]

        if row.turns and not seen and item["coverage"] != "partial":
            events.add("first_observed")
            seen = True

        if change is not None and change != 0:
            events.add("growth" if change > 0 else "decline")

            if not row.turns:
                events.add("inactive")

        if any(p["kind"] == "return" for p in item["parents"]):
            events.add("return")

        item["events"] = sorted(events)
