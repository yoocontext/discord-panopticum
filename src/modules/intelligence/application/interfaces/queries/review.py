from typing import Protocol

from modules.intelligence.application.contracts.analytics import Overview
from modules.intelligence.application.contracts.review import Candidate


class IReview(Protocol):
    async def queue(
        self,
        *,
        build: int,
        window: Overview,
        status: str,
        topic: int | None,
        after: tuple[int, int] | None,
        limit: int,
    ) -> list[Candidate]: ...
    async def decide(
        self,
        *,
        build: int,
        topic: int,
        editor: int,
        expected: int,
        status: str,
        title: str | None,
    ) -> int | None: ...
