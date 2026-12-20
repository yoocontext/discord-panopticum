import asyncio
from dataclasses import dataclass

from dishka import AsyncContainer

from bootstrap.background.embeddings import EmbeddingScheduler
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
    embeddings: EmbeddingScheduler

    async def __call__(
        self,
        command: ObserveCm,
    ) -> None:
        async with self.container() as request:
            use_case = await request.get(ObserveUc)
            result = await use_case.act(command=command)

        self.embeddings.changed(
            channel=command.source.channel_id,
            ids=result.changed,
        )


@dataclass(kw_only=True)
class HistoryScheduler:
    container: AsyncContainer
    embeddings: EmbeddingScheduler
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

                if result.source:
                    self.embeddings.changed(
                        channel=result.source.channel_id,
                        ids=result.changed,
                    )

                if result.worked:
                    continue

            await asyncio.sleep(self.idle)
