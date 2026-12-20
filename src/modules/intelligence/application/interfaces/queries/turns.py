from datetime import date
from typing import Protocol

from modules.intelligence.application.services.turns import Line


class ITurns(Protocol):
    async def next_day(
        self,
        *,
        build: int,
    ) -> tuple[int, date] | None: ...
    async def lines(
        self,
        *,
        build: int,
        channel: int,
        day: date,
    ) -> list[Line]: ...
    async def save(
        self,
        *,
        build: int,
        channel: int,
        day: date,
        lines: list[Line],
    ) -> None: ...
