from datetime import (
    date,
    timedelta,
)
from typing import Any

from modules.intelligence.application.api import (
    Activity,
    AnalyticsRs,
    Overview,
    Quote,
    TopicRank,
)
from modules.mcp.application.use_cases.mappers import evolution as dynamics
from modules.mcp.application.use_cases.mappers.output import stamp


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
        snapshot_version="monthly/v1",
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
        topics="ready"
        if result.ready
        else ("building" if result.enabled else "paused"),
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
                dict(
                    date=str(row.bucket),
                    **counts(row=row),
                )
                for row in series
            ],
        )

        if result.ready:
            dates = [str(row.bucket) for row in series]
            total = result.ranking[0] if result.ranking else None
            data.update(
                turns=total.turns if total else 0,
                turns_by_bucket=[
                    total.volume.get(day, 0) if total else 0 for day in dates
                ],
                top_topics=[
                    topic_summary(
                        rank=rank,
                        total=total,
                        dates=dates,
                    )
                    for rank in result.ranking[1:]
                ]
                if total
                else [],
            )

            data["top_directions"] = (
                direction_summaries(
                    result=result,
                    total=total,
                    dates=dates,
                )
                if total
                else []
            )

            if result.baseline:
                dynamics.compare(result=result, data=data)

            if result.months:
                states = dynamics.coverage(result=result, window=window)
                data["coverage_by_bucket"] = list(states.values())
                data["snapshot_revisions"] = [
                    row.revision
                    for row in result.months
                    if row.topic == result.months[0].topic
                ]
                dynamics.trends(
                    result=result, window=window, topics=data["top_topics"]
                )

    return data


def topic_summary(
    *,
    rank: TopicRank,
    total: TopicRank,
    dates: list[str],
) -> dict[str, Any]:
    return dict(
        topic_id=str(rank.topic),
        direction_id=str(rank.direction) if rank.direction else None,
        kind=rank.kind,
        status=rank.status,
        title=rank.title,
        revision=rank.revision,
        turns=rank.turns,
        discussions=rank.discussions,
        authors=rank.authors,
        active_days=rank.active_days,
        peak_day=str(rank.peak),
        share=round(rank.turns / total.turns, 6),
        turns_by_bucket=[rank.volume.get(day, 0) for day in dates],
        share_by_bucket=[
            round(rank.volume.get(day, 0) / total.volume[day], 6)
            if total.volume.get(day)
            else None
            for day in dates
        ],
    )


def details(
    *,
    result: AnalyticsRs,
    window: Overview,
    topic: str,
    direction: bool = False,
) -> dict[str, Any]:
    data = overview(
        result=result,
        window=window,
    )
    data["direction_id" if direction else "topic_id"] = topic

    if not result.activity or not result.ready:
        return data

    groups = data.pop("top_directions")
    topics = data.pop("top_topics")

    if not (groups if direction else topics):
        data["state"] = (
            "direction_unavailable" if direction else "topic_unavailable"
        )
        return data

    if direction:
        data["direction"] = groups[0]

    else:
        data["topic"] = topics[0]
        data["channels"] = [str(c) for c in result.ranking[1].channels]

    data.update(
        seed=result.seed,
        excerpts=excerpts(
            quotes=result.quotes,
            guild=result.publication.guild_id,
        ),
    )

    return data


def excerpts(
    *,
    quotes: list[Quote],
    guild: int,
) -> list[dict[str, Any]]:
    discussions: dict[int, dict[str, Any]] = {}
    turns: dict[int, dict[str, Any]] = {}

    for quote in quotes:
        channel = quote.channel
        link = f"https://discord.com/channels/{guild}/{channel}/{quote.message}"
        group = discussions.setdefault(
            quote.discussion,
            dict(
                topic_id=str(quote.topic),
                discussion_id=str(quote.discussion),
                channel_id=str(channel),
                turns=[],
            ),
        )

        if quote.turn not in turns:
            turn = dict(
                turn_id=str(quote.turn),
                author_id=str(quote.author),
                author_name=quote.name,
                jump_url=link,
                focal=quote.focal,
                oversized=quote.content is None,
            )
            turns[quote.turn] = turn
            group["turns"].append(turn)

        if quote.content is not None:
            turns[quote.turn].setdefault("messages", []).append(
                dict(
                    message_id=str(quote.message),
                    created_at=stamp(mid=quote.message),
                    reply_to_id=str(quote.reply) if quote.reply else None,
                    jump_url=link,
                    content=quote.content,
                )
            )

    return list(discussions.values())


def review(
    *,
    result: AnalyticsRs,
    topic: str | None,
    direction: bool = False,
) -> dict[str, Any]:
    state = status(result=result)

    if result.outside:
        return dict(state="outside_window")

    if (
        not result.ready
        or state["activity"]["built_channel_days"]
        != state["activity"]["expected_channel_days"]
    ):
        return dict(state="building" if result.enabled else "paused")

    if topic and not result.cards:
        return dict(
            state="direction_unavailable" if direction else "topic_unavailable"
        )

    cards = [
        dict(
            **{
                ("direction_id" if direction else "topic_id"): str(
                    card.candidate.topic
                )
            },
            revision=card.candidate.revision,
            reason=card.candidate.reason,
            discussions=card.candidate.discussions,
            authors=card.candidate.authors,
            excerpts=excerpts(
                quotes=card.quotes,
                guild=result.publication.guild_id,
            ),
            _next=card.next_cursor,
            _continuations=card.continuations,
        )
        for card in result.cards
    ]

    return dict(
        state="ready",
        remaining=result.cards[0].candidate.remaining if cards else 0,
        cards=cards,
    )


def evolution(
    *,
    result: AnalyticsRs,
    window: Overview,
    topic: str,
    direction: bool = False,
) -> dict[str, Any]:
    data = status(result=result)
    data["direction_id" if direction else "topic_id"] = topic

    if result.outside:
        data["state"] = "outside_window"

    elif not result.ready:
        data["state"] = "building" if result.enabled else "paused"

    elif not result.months:
        data["state"] = (
            "direction_unavailable" if direction else "topic_unavailable"
        )

    else:
        first = result.months[0]
        data.update(
            title=first.title,
            status=first.status,
            months=dynamics.timeline(
                direction=direction,
                rows=result.months,
                states=dynamics.coverage(result=result, window=window),
            ),
        )

    return data


def direction_summaries(
    *,
    result: AnalyticsRs,
    total: TopicRank,
    dates: list[str],
) -> list[dict[str, Any]]:
    groups: dict[int, dict[str, Any]] = {}

    for member in result.directions:
        group = groups.setdefault(
            member.direction,
            dict(
                direction_id=str(member.direction),
                title=member.group_title,
                status=member.group_status,
                revision=member.revision,
                turns=0,
                turns_by_bucket=[0] * len(dates),
                topics=[],
            ),
        )
        group["topics"].append(
            dict(
                topic_id=str(member.topic),
                title=member.title,
                status=member.status,
                turns=member.turns,
            )
        )
        group["turns"] += member.turns

        for i, day in enumerate(dates):
            group["turns_by_bucket"][i] += member.volume.get(day, 0)

    for group in groups.values():
        group["share"] = round(group["turns"] / total.turns, 6)

    return list(groups.values())
