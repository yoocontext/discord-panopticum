from datetime import (
    UTC,
    datetime,
)
from typing import Any

from modules.discord.application.api import (
    DiagnosticsRs,
    StatisticsRs,
)
from modules.intelligence.application.api import (
    Match,
    Record,
    SelectionCm,
    SelectionRs,
)
from modules.mcp.application.contracts.items import (
    Channels,
    Page,
    Resolve,
)

type Data = dict[str, Any]


def stamp(
    *,
    mid: int,
) -> str:
    return datetime.fromtimestamp(
        ((mid >> 22) + 1420070400000) / 1000, UTC
    ).isoformat()


def record(
    *,
    row: Record,
) -> Data:
    m = row.message
    content = m.content or ""

    return dict(
        message_id=str(m.message_id),
        channel_id=str(row.source.channel_id),
        guild_id=str(row.source.guild_id),
        created_at=stamp(mid=m.message_id),
        author_id=str(m.author_id),
        snippet=content[:300],
        truncated=len(content) > 300,
        jump_url=row.jump_url,
        files=len(m.attachments or ()),
    )


def hit(
    *,
    match: Match,
) -> Data:
    return dict(
        record(row=match.record),
        score=match.score,
        text_match=match.text_match,
        file_ids=list(map(str, match.file_ids)),
        best_file=str(match.best_file) if match.best_file else None,
    )


def selected(
    *,
    command: SelectionCm,
    result: SelectionRs,
) -> Data:
    data: Data = dict(
        selection_ref=result.ref,
        size=result.size,
        indexed=result.indexed,
        more=result.more,
    )

    if command.action == "compare":
        data.update(
            overlap=result.overlap,
            other_size=result.other_size,
            other_indexed=result.other_indexed,
            centroid_cosine=result.cosine,
        )

    if command.action in ("aggregate", "cluster"):
        data.update(
            groups=[
                dict(
                    key=g.key,
                    selection_ref=g.ref,
                    size=g.size,
                    participants=g.participants,
                    active_days=g.active_days,
                    first_at=g.first_at.isoformat(),
                    mean_length=g.mean_length,
                    indexed=g.indexed,
                    share=g.size / result.size,
                    anchor_ids=g.anchors,
                    spread=g.spread,
                )
                for g in result.groups
            ],
            total_groups=result.total_groups,
            ungrouped_indexed=result.noise,
        )

    if command.action == "similar":
        data.update(
            messages=[hit(match=m) for m in result.matches],
            missing=result.missing,
            unsupported=result.unsupported,
        )

    if command.action in ("sample", "read"):
        data.update(messages=[record(row=r) for r in result.records])

    if result.more and command.action == "read":
        data["before_id"] = str(result.records[-1].message.message_id)

    elif result.more and command.action != "similar":
        data["next_offset"] = command.offset + command.limit

    return data


def directory(
    *,
    item: Page,
    result: DiagnosticsRs,
    limit: int,
) -> Data:
    rows: list[Data] = []
    guilds: dict[str, str] = {}
    term = item.name.casefold() if isinstance(item, Resolve) else ""

    for entry in result.directory:
        gid = str(entry.source.guild_id)
        cid = str(entry.source.channel_id)

        if (
            isinstance(item, Channels)
            and item.guild_ids
            and gid not in item.guild_ids
        ):
            continue

        guilds[gid] = entry.guild

        if (
            term
            and term not in (entry.channel or "").casefold()
            and term != cid
        ):
            continue

        rows.append(
            dict(
                guild_id=gid,
                channel_id=cid,
                name=entry.channel,
                kind=entry.kind,
                loaded=entry.complete,
                since=stamp(mid=entry.since_id) if entry.since_id else None,
                gaps=[
                    (
                        g.from_at.isoformat(),
                        g.until_at.isoformat() if g.until_at else None,
                    )
                    for g in result.gaps
                    if g.source == entry.source
                ],
            )
        )

    servers = [
        dict(
            guild_id=k,
            name=v,
        )
        for k, v in guilds.items()
        if not term or term in v.casefold() or k == term
    ]

    if isinstance(item, Resolve):
        rows = servers + rows

    elif not isinstance(item, Channels):
        rows = servers

    end = item.offset + min(item.limit, limit)

    return dict(
        entries=rows[item.offset : end],
        next_offset=end if end < len(rows) else None,
    )


def statistics(
    *,
    result: StatisticsRs,
) -> Data:
    return dict(
        messages=result.messages,
        files=result.files,
        incomplete=result.history_incomplete,
        population=result.population.total if result.population else None,
        approximate=result.population.approximate
        if result.population
        else None,
        voice_peak=result.voice.peak,
        voice_average=result.voice.average,
        voice_incomplete=result.voice.incomplete,
        observed_seconds=result.voice.observed.total_seconds(),
    )
