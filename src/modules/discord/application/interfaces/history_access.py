from dataclasses import dataclass
from typing import Protocol

from modules.discord.application.contracts.sources import Source


@dataclass(frozen=True, slots=True, kw_only=True)
class HistoryGrants:
    """Only confirmed history rights, including private thread access."""

    bot: frozenset[Source]
    reader: frozenset[Source]


class IHistoryAccess(Protocol):
    async def current(
        self,
        *,
        reader_id: int,
        sources: frozenset[Source],
    ) -> HistoryGrants: ...
