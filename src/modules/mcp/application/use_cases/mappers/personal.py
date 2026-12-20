from collections import Counter
from datetime import date
from typing import Any

from modules.intelligence.application.api import (
    AnalyticsRs,
    Centroids,
    InterestVolume,
    Overview,
)
from modules.mcp.application.use_cases.mappers.analytics import status
from modules.mcp.application.use_cases.mappers.evolution import (
    coverage,
    rounded,
)


def render(
    *,
    result: AnalyticsRs,
    window: Overview,
    author: str,
    limit: int,
    evolution: bool,
) -> dict[str, Any]:
    data = status(result=result)
    profile = result.personal

    if not profile:
        data["state"] = (
            "outside_window"
            if result.outside
            else ("building" if result.enabled else "paused")
        )

        return data

    totals, *months = profile.centers
    counts: Counter[int] = Counter()
    monthly: Counter[date] = Counter()
    missing: Counter[date] = Counter()
    entries: dict[tuple[date, int], InterestVolume] = {}

    for row in profile.groups:
        monthly[row.month] += row.turns

        if row.identity:
            counts[row.identity] += row.turns
            entries[row.month, row.identity] = row
        else:
            missing[row.month] += row.turns

    turns = monthly.total()
    top = [key for key, _ in counts.most_common(limit)]
    data.update(
        user_id=author,
        name=profile.name,
        name_updated_at=None,
        start=window.period.start.isoformat(),
        end=window.period.end.isoformat(),
        personal_version=profile.version,
        turns=turns,
        unassigned=missing.total(),
        centroids=_centroids(row=totals),
        group_count=len(counts),
        other_turns=sum(counts.values()) - sum(counts[k] for k in top),
        minimum_turns=profile.minimum,
    )

    if evolution:
        data["group_ids"] = [str(key) for key in top]
        data["timeline"] = _timeline(
            months=months,
            states=coverage(
                result=result,
                window=window,
            ),
            entries=entries,
            top=top,
            monthly=monthly,
            missing=missing,
            minimum=profile.minimum,
        )

        return data

    data["groups"] = [
        dict(
            group_id=str(key),
            largest_overlap=dict(
                topic_id=str(overlap.topic),
                title=overlap.title,
                turns=overlap.turns,
            )
            if (overlap := profile.overlaps.get(key))
            else None,
            turns=counts[key],
            share=round(counts[key] / turns, 6),
            active_months=[
                str(month) for month in monthly if (month, key) in entries
            ],
        )
        for key in top
    ]
    data["server_topics"] = [
        dict(
            topic_id=str(t.topic),
            title=t.title,
            turns=t.turns,
            share=round(t.turns / turns, 6),
            server_share=round(t.server / t.total, 6),
            lift=round(t.turns * t.total / (turns * t.server), 6),
        )
        for t in profile.projection
        if turns
    ]

    return data


def _centroids(
    *,
    row: Centroids,
) -> dict[str, Any]:
    return dict(
        texts=row.texts,
        indexed=row.indexed,
        authors=row.authors,
        by_message=rounded(value=row.by_message),
        balanced=rounded(value=row.balanced),
        reason="no_vectors"
        if not row.indexed
        else "zero_sum"
        if row.by_message is None or row.balanced is None
        else None,
    )


def _timeline(
    *,
    months: list[Centroids],
    states: dict[date, str],
    entries: dict[tuple[date, int], InterestVolume],
    top: list[int],
    monthly: Counter[date],
    missing: Counter[date],
    minimum: int,
) -> list[dict[str, Any]]:
    timeline: list[dict[str, Any]] = []
    previous: list[float] | None = None
    last_counts: list[int] = []

    for row in months:
        month = row.month
        assert month is not None
        total = monthly[month]
        state = states[month]

        if state == "complete":
            if not total:
                state = "inactive"
            elif row.texts != row.indexed or missing[month]:
                state = "incomplete_vectors"
            elif total < minimum:
                state = "insufficient"

        values = [entries.get((month, key)) for key in top]
        counts = [v.turns if v else 0 for v in values]
        shares = [count / total for count in counts] if total else []
        comparable = state == "complete" and previous is not None
        timeline.append(
            dict(
                month=str(month),
                state=state,
                turns=total,
                unassigned=missing[month],
                centroids=_centroids(row=row),
                distance=rounded(value=row.distance) if comparable else None,
                shares=[round(s, 6) for s in shares] if total else None,
                change_pp=[
                    round(100 * (s - p), 6)
                    for s, p in zip(shares, previous, strict=True)
                ]
                if comparable and previous is not None
                else None,
                group_distance=[
                    rounded(value=v.distance)
                    if v and v.turns >= minimum and last_counts[i] >= minimum
                    else None
                    for i, v in enumerate(values)
                ]
                if comparable
                else None,
            )
        )

        previous = shares if state == "complete" else None
        last_counts = counts

    return timeline


def comparisons(
    *,
    result: AnalyticsRs,
    window: Overview,
    metric: str | None,
    author: str | None,
) -> dict[str, Any]:
    data = status(result=result)

    if result.comparisons is None:
        data["state"] = (
            "outside_window"
            if result.outside
            else ("building" if result.enabled else "paused")
        )

        return data

    rows = result.comparisons

    for row in rows:
        row["name_updated_at"] = None

    data.update(
        personal_version=result.personal_version,
        start=window.period.start.isoformat(),
        end=window.period.end.isoformat(),
    )

    if metric:
        data.update(
            user_id=author,
            rank_by=metric,
            minimum_turns=result.minimum,
            matches=rows,
        )

    else:
        states = coverage(result=result, window=window)

        data.update(
            events=rows,
            excluded_months=[
                str(k) for k, v in states.items() if v != "complete"
            ],
            causal=False,
        )

    return data
