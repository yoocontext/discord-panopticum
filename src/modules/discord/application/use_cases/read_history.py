from dataclasses import (
    dataclass,
    field,
    replace,
)
from datetime import (
    UTC,
    datetime,
)

from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.contracts.history import (
    Message,
    check_id,
)
from modules.discord.application.contracts.sources import Source
from modules.discord.application.interfaces.history import (
    IHistory,
    UnavailableError,
)
from modules.discord.application.interfaces.queries.history import (
    IHistoryQueries,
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
class ReadHistoryCm(BaseCm):
    source: Source
    before_id: int | None = None
    message_id: int | None = None
    attachment_id: int | None = None
    limit: int = 100

    def __post_init__(self) -> None:
        for value in (self.message_id, self.before_id, self.attachment_id):
            if value is not None:
                check_id(value=value)

        if not 1 <= self.limit <= 100 or (
            self.attachment_id and not self.message_id
        ):
            raise ValueError("Invalid history request")


@dataclass(frozen=True, slots=True, kw_only=True)
class ReadHistoryRs(BaseRs):
    messages: tuple[Message, ...] = ()
    jump_url: str | None = None
    attachment_url: str | None = field(
        default=None,
        repr=False,
    )


@dataclass(kw_only=True)
class ReadHistoryUc(BaseUc[ReadHistoryCm, ReadHistoryRs]):
    _session: AsyncSession
    _queries: IHistoryQueries
    _history: IHistory
    _readable: ReadableSourcesUc
    _policy: Policy

    async def act(
        self,
        *,
        command: ReadHistoryCm,
    ) -> ReadHistoryRs:
        access = ReadableSourcesCm(sources=frozenset({command.source}))
        since = self._policy.since_id(at=datetime.now(UTC))

        if not (await self._readable.act(command=access)).sources:
            return ReadHistoryRs()

        if command.message_id is not None:
            if command.message_id < since:
                return ReadHistoryRs()

            result = await self._open(
                command=command,
                message_id=command.message_id,
            )

        else:
            async with self._session.begin():
                messages = await self._queries.messages(
                    source=command.source,
                    before_id=command.before_id,
                    limit=command.limit,
                    since_id=since,
                )

            if not self._history.status().content:
                messages = tuple(
                    replace(
                        m,
                        content=None,
                        attachments=None,
                    )
                    for m in messages
                )

            result = ReadHistoryRs(messages=messages)

        if not (await self._readable.act(command=access)).sources:
            return ReadHistoryRs()

        return result

    async def _open(
        self,
        *,
        command: ReadHistoryCm,
        message_id: int,
    ) -> ReadHistoryRs:
        try:
            original = await self._history.original(
                source=command.source,
                message_id=message_id,
                attachment_id=command.attachment_id,
            )

        except UnavailableError:
            return ReadHistoryRs()

        if original is None:
            return ReadHistoryRs()

        return ReadHistoryRs(
            messages=(original.message,),
            jump_url=original.jump_url,
            attachment_url=original.attachment_url,
        )
