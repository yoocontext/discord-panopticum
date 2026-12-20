from typing import Protocol

from modules.intelligence.application.contracts.embedding import Vector


class InvalidMediaError(Exception):
    pass


class IEncoder(Protocol):
    async def texts(
        self,
        *,
        texts: list[str],
        query: bool,
    ) -> list[Vector]: ...

    async def visual(
        self,
        *,
        data: bytes,
        video: bool,
    ) -> Vector: ...
