from dataclasses import dataclass
from hashlib import sha256

from modules.intelligence.application.contracts.analytics import (
    Overview,
    boundary,
)
from modules.intelligence.application.contracts.excerpts import Quote


@dataclass(frozen=True, slots=True, kw_only=True)
class Review:
    status: str
    cursor: str | None
    sample_cursor: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class Candidate:
    reason: str | None
    topic: int
    revision: int
    discussions: int
    authors: int
    remaining: int


@dataclass(frozen=True, slots=True, kw_only=True)
class Card:
    candidate: Candidate
    quotes: list[Quote]
    next_cursor: str | None
    continuations: list[str | None]


@dataclass(frozen=True, slots=True, kw_only=True)
class Cursor:
    build: int
    window: Overview
    scope: str

    def encode(
        self,
        *,
        first: int,
        second: int,
    ) -> str:
        lo = boundary(at=self.window.period.start)
        hi = boundary(at=self.window.period.end)
        payload = f"{first}.{second}"
        context = f"{self.build}:{lo}:{hi}:{self.scope}:{payload}"
        digest = sha256(context.encode()).hexdigest()[:24]

        return f"{payload}.{digest}"

    def decode(
        self,
        *,
        value: str,
    ) -> tuple[int, int]:
        left, right, _ = value.split(".")
        first, second = int(left), int(right)

        if not (0 <= first < 2**63 and 0 <= second < 2**63):
            raise ValueError

        if value != self.encode(first=first, second=second):
            raise StaleCursorError

        return first, second


class StaleCursorError(Exception):
    pass
