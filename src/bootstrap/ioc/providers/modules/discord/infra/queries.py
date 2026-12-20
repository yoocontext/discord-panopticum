from dishka import (
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType]
)

from modules.discord.application.interfaces.queries.history import (
    IHistoryQueries,
)
from modules.discord.infra.queries.history import HistoryQueries


class DiscordQueriesProvider(Provider):
    history = provide(
        HistoryQueries,
        provides=IHistoryQueries,
        scope=Scope.REQUEST,
    )
