import asyncio
from dataclasses import dataclass

from dishka import AsyncContainer

from modules.discord.application.api import (
    ObserveCm,
    ObserveUc,
    SyncCm,
    SyncUc,
)
from modules.discord.infra.sdk.client import Bot


@dataclass(kw_only=True)
class EventSink:
    container: AsyncContainer

    async def __call__(
        self,
        command: ObserveCm,
    ) -> None:
        async with self.container() as request:
            use_case = await request.get(ObserveUc)
            await use_case.act(command=command)


@dataclass(kw_only=True)
class HistoryScheduler:
    container: AsyncContainer
    client: Bot
    idle: float

    async def connect(
        self,
        *,
        token: str,
    ) -> None:
        await self.client.start(token, reconnect=True)

        if not self.client.is_closed():
            raise RuntimeError("Discord Gateway stopped unexpectedly")

    async def run(self) -> None:
        while True:
            if self.client.connected and self.client.voice.ready:
                async with self.container() as request:
                    use_case = await request.get(SyncUc)
                    result = await use_case.act(command=SyncCm())

                if result.worked:
                    continue

            await asyncio.sleep(self.idle)
