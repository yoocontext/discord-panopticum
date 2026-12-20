from typing import Protocol

from modules.intelligence.application.contracts.analytics import Publication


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
