from typing import Protocol


class ITopics(Protocol):
    async def match(
        self,
        *,
        build: int,
        limit: int,
        neighbors: int,
        threshold: float,
    ) -> int: ...
