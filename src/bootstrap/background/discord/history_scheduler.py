import asyncio
from dataclasses import dataclass

from dishka import AsyncContainer

from bootstrap.background.embeddings import EmbeddingScheduler
from modules.discord.application.api import (
    SyncCm,
    SyncUc,
)
from modules.discord.delivery.api.v1.events.gateway import Bot


@dataclass(kw_only=True)
class HistoryScheduler:
    container: AsyncContainer
    embeddings: EmbeddingScheduler
    client: Bot
    idle: float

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
