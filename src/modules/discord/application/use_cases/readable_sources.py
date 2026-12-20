from dataclasses import dataclass

from modules.discord.application.contracts.sources import (
    ReadingScope,
    Source,
)
from modules.discord.application.interfaces.history_access import IHistoryAccess
from seedwork.application.command import BaseCm
from seedwork.application.result import BaseRs
from seedwork.application.use_case import BaseUc


@dataclass(frozen=True, slots=True, kw_only=True)
class ReadableSourcesCm(BaseCm):
    sources: frozenset[Source] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ReadableSourcesRs(BaseRs):
    sources: frozenset[Source]


@dataclass(kw_only=True)
class ReadableSourcesUc(BaseUc[ReadableSourcesCm, ReadableSourcesRs]):
    _scope: ReadingScope
    _access: IHistoryAccess

    async def act(
        self,
        *,
        command: ReadableSourcesCm,
    ) -> ReadableSourcesRs:
        candidates = self._scope.sources

        if command.sources is not None:
            candidates &= command.sources

        if self._scope.reader_id is None or not candidates:
            return ReadableSourcesRs(sources=frozenset())

        grants = await self._access.current(
            reader_id=self._scope.reader_id,
            sources=candidates,
        )

        readable = candidates & grants.bot & grants.reader

        return ReadableSourcesRs(sources=readable)
