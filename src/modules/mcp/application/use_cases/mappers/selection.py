from modules.intelligence.application.api import (
    Filters,
    Selection,
    SelectionCm,
    Source,
)
from modules.mcp.application.contracts.items import (
    Aggregate,
    Cluster,
    Compare,
    Read,
    Sample,
    Select,
    Similar,
)


def command(
    *,
    item: Select | Compare | Cluster | Similar | Read,
    sources: frozenset[Source],
    limit: int,
) -> SelectionCm:
    if isinstance(item, Read):
        source = Source(
            guild_id=int(item.guild_id),
            channel_id=int(item.channel_id),
        )

        return SelectionCm(
            action="read",
            limit=min(limit, item.limit),
            selection=Selection(
                sources=sources & {source},
                filters=Filters(
                    period=item.period.period() if item.period else None
                ),
                before=int(item.before_id) if item.before_id else None,
            ),
        )

    if isinstance(item, Select):
        if (
            bool(item.other_ref) != bool(item.operation)
            or (item.selection_ref and (item.scope or item.message_ids))
            or (item.operation and not item.selection_ref)
        ):
            raise ValueError

        return SelectionCm(
            selection=Selection(
                sources=sources,
                filters=item.scope.filters() if item.scope else Filters(),
                ids=frozenset(map(int, item.message_ids))
                if item.message_ids
                else None,
                contains=item.contains,
                ref=item.selection_ref,
                other=item.other_ref,
                operation=item.operation,
            )
        )

    if isinstance(item, Similar):
        if bool(item.selection_ref) == bool(item.message_ids):
            raise ValueError

        return SelectionCm(
            action="similar",
            limit=min(limit, item.limit),
            target=item.target.filters(),
            selection=Selection(
                sources=sources,
                ref=item.selection_ref,
                ids=frozenset(map(int, item.message_ids))
                if item.message_ids
                else None,
            ),
        )

    if isinstance(item, Compare):
        return SelectionCm(
            action="compare",
            selection=Selection(
                sources=sources,
                ref=item.selection_ref,
                other=item.other_ref,
            ),
        )

    return SelectionCm(
        action="aggregate"
        if isinstance(item, Aggregate)
        else "sample"
        if isinstance(item, Sample)
        else "cluster",
        selection=Selection(
            sources=sources,
            ref=item.selection_ref,
        ),
        limit=min(item.limit, limit),
        offset=item.offset,
        by=item.by if isinstance(item, Aggregate) else "day",
        sample=item.method if isinstance(item, Sample) else "latest",
        seed=item.seed if isinstance(item, Sample) else 0,
    )
