from dataclasses import dataclass


@dataclass(frozen=True, slots=True, kw_only=True)
class Quote:
    topic: int
    discussion: int
    channel: int
    turn: int
    message: int
    reply: int | None
    author: int
    name: str | None
    content: str | None
    focal: bool
