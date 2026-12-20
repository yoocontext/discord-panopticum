from dataclasses import dataclass

from dishka import (
    Provider,
    Scope,
    from_context,
)

from modules.discord.application.api import Source
from modules.discord.application.contracts.voice import VoiceAccess
from modules.discord.application.interfaces.history_access import (
    HistoryGrants,
    IHistoryAccess,
)


@dataclass(kw_only=True)
class SyntheticAccess:
    bot: set[Source]
    readers: dict[int, set[Source]]

    async def current(
        self,
        *,
        reader_id: int,
        sources: frozenset[Source],
    ) -> HistoryGrants:
        return HistoryGrants(
            bot=frozenset(self.bot),
            reader=frozenset(self.readers.get(reader_id, set())),
        )


class SyntheticAccessProvider(Provider):
    grants = from_context(
        IHistoryAccess,
        scope=Scope.APP,
        override=True,
    )


class NamedAccessProvider(Provider):
    access = from_context(
        VoiceAccess,
        scope=Scope.APP,
        override=True,
    )
