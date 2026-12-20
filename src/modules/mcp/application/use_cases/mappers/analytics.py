from datetime import (
    date,
    timedelta,
)
from typing import Any

from modules.intelligence.application.api import (
    Activity,
    AnalyticsRs,
    Overview,
)


def ranges(
    *,
    days: list[date],
) -> list[list[str]]:
    result: list[list[str]] = []

    for day in days:
        end = str(day + timedelta(days=1))

        if result and result[-1][1] == str(day):
            result[-1][1] = end

        else:
            result.append([str(day), end])

    return result


def status(
    *,
    result: AnalyticsRs,
) -> dict[str, Any]:
    rows = result.days
    channels = len(result.publication.channels)
    ready = [r.day for r in rows if r.built == channels]
    latest = max((r.latest for r in rows if r.latest), default=None)
    texts = sum(r.texts for r in rows)
    indexed = sum(r.indexed for r in rows)
    failed = sum(r.failed for r in rows)
    pending = texts - indexed - failed
    state = "ready" if len(ready) == result.expected and ready else "building"

    return dict(
        state=state if result.enabled else "paused",
        build_id=str(result.build) if result.build else None,
        version=result.publication.algorithm,
        channels=channels,
        history=dict(
            synced=ranges(days=[r.day for r in rows if r.synced and not r.gap]),
            gaps=ranges(days=[r.day for r in rows if r.gap]),
            loading=ranges(days=[r.day for r in rows if not r.synced]),
        ),
        embeddings=dict(
            profile=result.publication.profile,
            enabled_channels=result.embedding_channels,
            texts=texts,
            indexed=indexed,
            failed=failed,
            pending=pending,
            complete=ranges(
                days=[
                    r.day
                    for r in rows
                    if r.built == channels and r.texts == r.indexed
                ]
            ),
        ),
        activity=dict(
            ready=ranges(days=ready),
            expected_channel_days=result.expected * channels,
            built_channel_days=sum(r.built for r in rows),
            last_build=latest.isoformat() if latest else None,
            seconds_since_build=max(
                0, int((result.now - latest).total_seconds())
            )
            if latest
            else None,
        ),
        topics="not_implemented",
    )


def counts(
    *,
    row: Activity,
) -> dict[str, int]:
    return dict(
        messages=row.messages,
        authors=row.authors,
        active_days=row.active_days,
        texts=row.texts,
        indexed=row.indexed,
        failed=row.failed,
    )


def overview(
    *,
    result: AnalyticsRs,
    window: Overview,
) -> dict[str, Any]:
    data = status(result=result)
    data.pop("embeddings")
    data.update(
        start=window.period.start.isoformat(),
        end=window.period.end.isoformat(),
        bucket=window.bucket,
        profile=result.publication.profile,
    )

    if result.outside:
        data["state"] = "outside_window"

    if result.activity:
        totals, *series = result.activity
        data.update(
            totals=counts(row=totals),
            timeline=[
                dict(date=str(row.bucket), **counts(row=row)) for row in series
            ],
        )

    return data
