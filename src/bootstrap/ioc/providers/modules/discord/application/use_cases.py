from dishka import (
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType]
)

from modules.discord.application.api import (
    DiagnosticsUc,
    ObserveUc,
    ReadHistoryUc,
    SyncUc,
)
from modules.discord.application.services.projection import Projection


class DiscordUseCasesProvider(Provider):
    scope = Scope.REQUEST
    projection = provide(Projection)
    sync = provide(SyncUc)
    observe = provide(ObserveUc)
    read = provide(ReadHistoryUc)
    diagnostics = provide(DiagnosticsUc)
