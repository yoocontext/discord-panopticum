from datetime import date, datetime
from typing import Protocol

from modules.intelligence.application.contracts.analytics import TopicEvidence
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

    async def direction_history(
        self,
        *,
        build: int,
        direction: int,
        first: date,
        last: date,
    ) -> list[TopicMonth]: ...

    async def evidence(
        self,
        *,
        build: int,
        words: int,
    ) -> list[TopicEvidence]: ...

    async def replace_directions(
        self,
        *,
        build: int,
        version: str,
        membership: dict[int, int],
    ) -> None: ...
