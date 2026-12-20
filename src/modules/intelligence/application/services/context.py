from collections.abc import Iterator

from modules.discord.application.api import (
    Message,
    Record,
    Source,
    Surroundings,
)
from modules.intelligence.application.contracts.context import (
    ContextLine,
    Reason,
)


def _continues(
    *,
    left: Message,
    right: Message,
) -> bool:
    return (
        left.author_id == right.author_id
        and bool(left.content and left.content.strip())
        and bool(right.content and right.content.strip())
        and (right.message_id >> 22) - (left.message_id >> 22) <= 30000
        and (right.reply_to_id is None or right.reply_to_id == left.reply_to_id)
    )


def _side(
    *,
    window: Surroundings,
    forward: bool,
) -> Iterator[tuple[Message, Reason]]:
    previous = window.original
    same = True

    for index, item in enumerate(window.after if forward else window.before):
        left, right = (previous, item) if forward else (item, previous)

        if right.message_id in window.breaks or item.content is None:
            break

        same = same and _continues(
            left=left,
            right=right,
        )

        if same:
            yield item, Reason.UTTERANCE

        elif index >= 2:
            break

        delta = abs(
            (item.message_id >> 22) - (window.original.message_id >> 22)
        )

        if index < 2 and delta <= 60000:
            yield item, Reason.NEIGHBOR

        previous = item


def _evidence(
    *,
    window: Surroundings,
) -> Iterator[tuple[Message, Reason]]:
    yield window.original, Reason.ORIGINAL

    if window.parent:
        yield window.parent, Reason.PARENT

    for reply in window.replies:
        yield reply, Reason.REPLY

    yield from _side(
        window=window,
        forward=False,
    )
    yield from _side(
        window=window,
        forward=True,
    )


def assemble(
    *,
    source: Source,
    window: Surroundings,
) -> tuple[ContextLine, ...]:
    items: dict[int, Message] = {}
    reasons: dict[int, set[Reason]] = {}

    for message, reason in _evidence(window=window):
        items[message.message_id] = message
        reasons.setdefault(message.message_id, set()).add(reason)

    return tuple(
        ContextLine(
            record=Record(
                source=source,
                message=items[key],
            ),
            reasons=frozenset(reasons[key]),
        )
        for key in sorted(items)
    )
