import asyncio
import logging
from collections.abc import Callable
from dataclasses import (
    dataclass,
    field,
)

from dishka import AsyncContainer

from modules.intelligence.application.api import (
    IndexCm,
    IndexUc,
    SemanticUnavailableError,
)

logger = logging.getLogger(__name__)


@dataclass(kw_only=True)
class EmbeddingScheduler:
    container: AsyncContainer
    interval: float
    capacity: int
    pending: set[tuple[int, int]] = field(default_factory=set[tuple[int, int]])
    wake: asyncio.Event = field(default_factory=asyncio.Event)

    def changed(
        self,
        *,
        channel: int,
        ids: frozenset[int],
    ) -> None:
        for key in ids:
            if len(self.pending) >= self.capacity:
                break

            self.pending.add((channel, key))

        if self.pending:
            self.wake.set()

    async def run(
        self,
        *,
        ready: Callable[[], bool],
    ) -> None:
        while True:
            # an offline gateway makes every channel look inaccessible
            if not ready():
                await asyncio.sleep(self.interval)
                continue

            try:
                await self._cycle(ready=ready)

            except SemanticUnavailableError:
                logger.warning("Embedding model unavailable, retrying later")
                await asyncio.sleep(self.interval)

            except Exception as error:
                logger.error(
                    "Embedding scan failed (%s), retrying later",
                    type(error).__name__,
                )
                await asyncio.sleep(self.interval)

    async def _cycle(
        self,
        *,
        ready: Callable[[], bool],
    ) -> None:
        while ready():
            if self.pending:
                await self._step(hint=self.pending.pop())

            if not ready():
                return

            if await self._step(hint=None):
                break

        # a hint during idle time should not restart the whole sweep
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.interval

        while ready() and loop.time() < deadline:
            if self.pending:
                await self._step(hint=self.pending.pop())

            else:
                self.wake.clear()

                try:
                    async with asyncio.timeout_at(deadline):
                        await self.wake.wait()

                except TimeoutError:
                    break

    async def _step(
        self,
        *,
        hint: tuple[int, int] | None,
    ) -> bool:
        related = frozenset(
            message
            for channel, message in self.pending
            if hint is not None and channel == hint[0]
        )

        if hint is not None:
            self.pending.difference_update((hint[0], m) for m in related)

        async with self.container() as request:
            index = await request.get(IndexUc)
            result = await index.act(
                command=IndexCm(
                    hint=hint,
                    related=related,
                ),
            )

        return result.done
