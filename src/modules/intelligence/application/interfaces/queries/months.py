from datetime import date, datetime
from typing import Protocol

from modules.intelligence.application.contracts.evolution import TopicMonth


class IMonths(Protocol):
    async def pending(self, *, build: int, limit: int) -> list[date]: ...

    async def publish(
        self, *, build: int, month: date, at: datetime
    ) -> None: ...

    async def connect(
        self, *, build: int, neighbors: int, threshold: float
    ) -> None: ...

    async def history(
        self, *, build: int, first: date, last: date, topics: list[int]
    ) -> list[TopicMonth]: ...
