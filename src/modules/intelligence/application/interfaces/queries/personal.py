from datetime import date
from typing import Protocol

from modules.intelligence.application.contracts.analytics import Overview
from modules.intelligence.application.contracts.personal import (
    Interest,
    Observation,
    Personal,
)


class IPersonal(Protocol):
    async def pending(
        self,
        *,
        build: int,
        version: str,
        limit: int,
    ) -> list[date]: ...

    async def observations(
        self,
        *,
        build: int,
        month: date,
    ) -> list[Observation]: ...

    async def publish(
        self,
        *,
        build: int,
        month: date,
        version: str,
        groups: list[Interest],
    ) -> None: ...

    async def profile(
        self,
        *,
        build: int,
        window: Overview,
        author: int,
        minimum: int,
        version: str,
        limit: int,
    ) -> Personal: ...
