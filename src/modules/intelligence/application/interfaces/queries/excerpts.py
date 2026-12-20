from typing import Protocol

from modules.intelligence.application.contracts.analytics import Overview
from modules.intelligence.application.contracts.excerpts import Quote


class IExcerpts(Protocol):
    async def sample(
        self,
        *,
        build: int,
        topic: int,
        window: Overview,
        seed: int,
        direction: bool = False,
    ) -> list[Quote]: ...

    async def page(
        self,
        *,
        build: int,
        topic: int,
        window: Overview,
        seed: int,
        direction: bool = False,
        skipped: int,
        first_only: bool = False,
    ) -> tuple[list[Quote], int]: ...
