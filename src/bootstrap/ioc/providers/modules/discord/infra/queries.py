from dishka import (
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType]
)

from modules.discord.application.interfaces.queries.history import (
    IHistoryQueries,
)
from modules.discord.application.interfaces.queries.search import ISearchQueries
from modules.discord.application.interfaces.queries.statistics import (
    IStatisticsQueries,
)
from modules.discord.application.interfaces.queries.voice import IVoiceQueries
from modules.discord.infra.queries.history import HistoryQueries
from modules.discord.infra.queries.search import SearchQueries
from modules.discord.infra.queries.statistics import StatisticsQueries
from modules.discord.infra.queries.voice import VoiceQueries


class DiscordQueriesProvider(Provider):
    history = provide(
        HistoryQueries,
        provides=IHistoryQueries,
        scope=Scope.REQUEST,
    )
    voice = provide(
        VoiceQueries,
        provides=IVoiceQueries,
        scope=Scope.REQUEST,
    )
    statistics = provide(
        StatisticsQueries,
        provides=IStatisticsQueries,
        scope=Scope.REQUEST,
    )
    search = provide(
        SearchQueries,
        provides=ISearchQueries,
        scope=Scope.REQUEST,
    )
