from dataclasses import (
    dataclass,
    replace,
)
from datetime import datetime

from modules.discord.application.contracts.history import (
    Message,
    Origin,
    check_id,
)
from modules.discord.application.contracts.sources import Source
from modules.discord.application.interfaces.queries.history import (
    IHistoryQueries,
)


def changed(
    *,
    current: Message,
    incoming: Message,
) -> bool:
    if current.edited_at and (
        not incoming.edited_at or incoming.edited_at < current.edited_at
    ):
        return False

    if incoming.content is None and current.content is not None:
        return False

    return replace(incoming, pinned=current.pinned) != current


@dataclass(frozen=True, slots=True, kw_only=True)
class Applied:
    changed: frozenset[int]
    ambiguous: frozenset[int]


@dataclass(kw_only=True)
class Projection:
    _queries: IHistoryQueries

    async def apply(
        self,
        *,
        source: Source,
        since_id: int,
        messages: tuple[Message, ...],
        deleted: frozenset[int],
        origin: Origin,
        at: datetime,
    ) -> Applied:
        for value in deleted:
            check_id(value=value)

        candidates = {
            m.message_id: m for m in messages if m.message_id >= since_id
        }
        removed = frozenset(i for i in deleted if i >= since_id)

        if not candidates and not removed:
            return Applied(
                changed=frozenset(),
                ambiguous=frozenset(),
            )

        snapshot = await self._queries.snapshot(
            source=source,
            ids=list(candidates.keys() | removed),
        )

        removed -= snapshot.deleted
        updates: list[Message] = []
        revisions: dict[int, int] = {}
        ambiguous: set[int] = set()

        for key, message in candidates.items():
            if key in snapshot.deleted or key in removed:
                continue

            current = snapshot.messages.get(key)

            if current is not None:
                if not changed(
                    current=current,
                    incoming=message,
                ):
                    continue

                if (
                    current.content is not None
                    and current.edited_at == message.edited_at
                    and origin != Origin.REFRESH
                ):
                    ambiguous.add(key)
                    continue

                revisions[key] = snapshot.revisions.get(key, 0) + 1

            updates.append(message)

        for key in removed:
            revisions[key] = snapshot.revisions.get(key, 0) + 1

        await self._queries.write(
            source=source,
            messages=tuple(updates),
            deleted=removed,
            revisions=revisions,
            origin=origin,
            at=at,
        )

        return Applied(
            changed=frozenset(m.message_id for m in updates) | removed,
            ambiguous=frozenset(ambiguous),
        )
