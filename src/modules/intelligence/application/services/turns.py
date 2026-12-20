from dataclasses import dataclass


@dataclass(kw_only=True)
class Line:
    id: int
    author: int
    reply: int | None
    content: str | None
    segment: int
    vector: tuple[float, ...] | None
    turn: int = 0
    discussion: int | None = None
    parent: int | None = None
    reason: str | None = None


def join_lines(
    *,
    lines: list[Line],
    pause_ms: int,
) -> None:
    previous: Line | None = None

    for line in lines:
        if not line.content:
            previous = None
            continue

        if not line.turn:
            continuation = (
                previous is not None
                and previous.author == line.author
                and previous.segment == line.segment
                and (line.id >> 22) - (previous.id >> 22) <= pause_ms
                and (line.reply is None or line.reply == previous.reply)
            )
            line.turn = previous.turn if previous and continuation else line.id

        previous = line
