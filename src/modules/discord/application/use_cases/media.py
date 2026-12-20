from dataclasses import (
    dataclass,
    field,
)
from datetime import (
    UTC,
    datetime,
)

from modules.discord.application.contracts.sources import Source
from modules.discord.application.interfaces.history import (
    IHistory,
    UnavailableError,
)
from modules.discord.application.services.schedule import Policy
from modules.discord.application.use_cases.readable_sources import (
    ReadableSourcesCm,
    ReadableSourcesUc,
)
from seedwork.application.command import BaseCm
from seedwork.application.result import BaseRs
from seedwork.application.use_case import BaseUc


@dataclass(frozen=True, slots=True, kw_only=True)
class MediaCm(BaseCm):
    source: Source
    message_id: int
    attachment_id: int
    size: int
    budget: int


@dataclass(frozen=True, slots=True, kw_only=True)
class MediaRs(BaseRs):
    data: bytes | None = field(
        default=None,
        repr=False,
    )


@dataclass(kw_only=True)
class MediaUc(BaseUc[MediaCm, MediaRs]):
    _history: IHistory
    _readable: ReadableSourcesUc
    _policy: Policy

    async def act(
        self,
        *,
        command: MediaCm,
    ) -> MediaRs:
        access = ReadableSourcesCm(sources=frozenset({command.source}))

        if (
            not 0 < command.size <= command.budget
            or command.message_id < self._policy.since_id(at=datetime.now(UTC))
        ):
            return MediaRs()

        if (
            not self._history.status().content
            or not (await self._readable.act(command=access)).sources
        ):
            return MediaRs()

        try:
            data = await self._history.media(
                source=command.source,
                message_id=command.message_id,
                attachment_id=command.attachment_id,
                size=command.size,
            )

        except UnavailableError:
            return MediaRs()

        if not (await self._readable.act(command=access)).sources:
            return MediaRs()

        return MediaRs(data=data)
