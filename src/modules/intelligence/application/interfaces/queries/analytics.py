from datetime import (
    date,
    datetime,
)
from typing import Protocol

from modules.intelligence.application.contracts.analytics import (
    Activity,
    CoverageDay,
    DirectionTopic,
    Overview,
    Publication,
    TopicRank,
)


class IAnalytics(Protocol):
    async def find(
        self,
        *,
        publication: Publication,
    ) -> int | None: ...

    async def register(
        self,
        *,
        publication: Publication,
    ) -> int: ...

    async def schedule(
        self,
        *,
        build: int,
        first: date,
        last: date,
    ) -> None: ...

    async def publish(
        self,
        *,
        build: int,
        at: datetime,
        limit: int,
    ) -> int: ...

    async def coverage(
        self,
        *,
        build: int,
        first: date,
        last: date,
    ) -> list[CoverageDay]: ...

    async def snapshot_for_write(self) -> None: ...

    async def snapshot(self) -> None: ...

    async def activity(
        self,
        *,
        build: int,
        window: Overview,
    ) -> list[Activity]: ...

    async def catalogue_ready(self, *, build: int) -> bool: ...

    async def ready(
        self,
        *,
        build: int,
        version: str,
    ) -> bool: ...

    async def ranking(
        self,
        *,
        build: int,
        window: Overview,
        topic: int | None,
        limit: int,
    ) -> list[TopicRank]: ...

    async def volume(
        self, *, build: int, window: Overview, topics: list[int]
    ) -> dict[int, int]: ...

    async def directions(
        self,
        *,
        build: int,
        window: Overview,
        limit: int,
        direction: int | None = None,
    ) -> list[DirectionTopic]: ...
