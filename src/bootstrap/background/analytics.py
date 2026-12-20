import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass

from dishka import AsyncContainer

from modules.intelligence.application.api import BuildCm, BuildUc

logger = logging.getLogger(__name__)


@dataclass(kw_only=True)
class AnalyticsScheduler:
    container: AsyncContainer
    guilds: tuple[int, ...]
    interval: float
    pause: float

    async def run(
        self,
        *,
        ready: Callable[[], bool],
    ) -> None:
        while True:
            busy = False

            for guild in self.guilds:
                if not ready():
                    break

                try:
                    async with self.container() as request:
                        worker = await request.get(BuildUc)
                        result = await worker.act(
                            command=BuildCm(guild_id=guild)
                        )
                        busy |= result.processed > 0 or result.rebuilt > 0

                except Exception as error:
                    logger.error("Analytics failed (%s)", type(error).__name__)

            await asyncio.sleep(self.pause if busy else self.interval)
