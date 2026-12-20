from dishka import (
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType]
)

from bootstrap.settings import Settings
from modules.discord.application.contracts.sources import (
    ReadingScope,
    Source,
)
from modules.discord.application.interfaces.history_access import IHistoryAccess
from modules.discord.application.use_cases.readable_sources import (
    ReadableSourcesUc,
)
from modules.discord.infra.disconnected import DisconnectedHistoryAccess


class DiscordAccessProvider(Provider):
    history_access = provide(
        DisconnectedHistoryAccess,
        provides=IHistoryAccess,
        scope=Scope.APP,
    )

    readable_sources = provide(
        ReadableSourcesUc,
        scope=Scope.REQUEST,
    )

    @provide(scope=Scope.APP)
    def reading_scope(
        self,
        settings: Settings,
    ) -> ReadingScope:
        sources = frozenset(
            Source(
                guild_id=guild_id,
                channel_id=channel_id,
            )
            for guild_id, channels in settings.discord.sources.items()
            for channel_id in channels
        )

        return ReadingScope(
            reader_id=settings.discord.reader_id,
            sources=sources,
        )
