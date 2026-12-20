from datetime import (
    date,
    datetime,
)
from typing import Protocol

from modules.intelligence.application.contracts.analytics import (
    Activity,
    CoverageDay,
    Overview,
    Publication,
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
