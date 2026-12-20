from typing import Protocol

from modules.discord.application.api import Catalog
from modules.intelligence.application.contracts.selection import Point


class ISelectionQueries(Protocol):
    async def points(
        self,
        *,
        catalog: Catalog,
        ids: frozenset[int] | None,
        contains: str | None,
        limit: int,
        channels: list[int],
        profile: str,
        before: int | None,
    ) -> list[Point]: ...
