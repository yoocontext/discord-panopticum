from modules.discord.application.contracts.sources import Source
from modules.discord.application.interfaces.history_access import HistoryGrants


class DisconnectedHistoryAccess:
    async def current(
        self,
        *,
        reader_id: int,
        sources: frozenset[Source],
    ) -> HistoryGrants:
        return HistoryGrants(
            bot=frozenset(),
            reader=frozenset(),
        )
