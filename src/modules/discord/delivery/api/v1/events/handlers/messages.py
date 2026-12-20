from dataclasses import dataclass
from typing import Protocol

from dishka import AsyncContainer

from modules.discord.application.api import (
    ObserveCm,
    ObserveUc,
)


class MessageChanges(Protocol):
    def changed(
        self,
        *,
        channel: int,
        ids: frozenset[int],
    ) -> None: ...


@dataclass(kw_only=True)
class MessageHandler:
    container: AsyncContainer
    embeddings: MessageChanges

    async def observe(
        self,
        *,
        command: ObserveCm,
    ) -> None:
        async with self.container() as request:
            use_case = await request.get(ObserveUc)
            result = await use_case.act(command=command)

        self.embeddings.changed(
            channel=command.source.channel_id,
            ids=result.changed,
        )
