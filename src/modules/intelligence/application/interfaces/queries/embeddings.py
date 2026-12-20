from typing import Protocol

from modules.intelligence.application.contracts.embedding import (
    Catalog,
    Encoded,
    Page,
    Profile,
    Ranking,
    Vector,
)


class IEmbeddings(Protocol):
    async def position(self) -> tuple[int, int]: ...

    async def page(
        self,
        *,
        catalog: Catalog,
        profile: Profile,
        cursor: tuple[int, int],
        ids: frozenset[int],
    ) -> Page: ...

    async def save(
        self,
        *,
        catalog: Catalog,
        profile: Profile,
        values: list[Encoded],
    ) -> int: ...

    async def advance(
        self,
        *,
        cursor: tuple[int, int] | None,
    ) -> None: ...

    async def rank(
        self,
        *,
        catalog: Catalog,
        profile: Profile,
        vector: Vector,
        limit: int,
        kinds: frozenset[int],
    ) -> Ranking: ...
