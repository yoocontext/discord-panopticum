from dishka import (
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType]
)

from modules.discord.application.api import (
    CatalogUc,
    DiagnosticsUc,
    LookupUc,
    MediaUc,
    ObserveUc,
    ReadHistoryUc,
    StatisticsUc,
    SurroundingsUc,
    SyncUc,
)
from modules.discord.application.contracts.voice import VoiceAccess
from modules.discord.application.services.history_progress import (
    HistoryProgress,
)
from modules.discord.application.services.projection import Projection
from modules.discord.application.use_cases.voice import VoiceUc


class DiscordUseCasesProvider(Provider):
    scope = Scope.REQUEST
    progress = provide(HistoryProgress, scope=Scope.APP)
    catalog = provide(CatalogUc)
    media = provide(MediaUc)
    lookup = provide(LookupUc)
    surroundings = provide(SurroundingsUc)
    projection = provide(Projection)
    sync = provide(SyncUc)
    observe = provide(ObserveUc)
    read = provide(ReadHistoryUc)
    diagnostics = provide(DiagnosticsUc)
    voice = provide(VoiceUc)
    statistics = provide(StatisticsUc)

    @provide(scope=Scope.APP)
    def voice_access(self) -> VoiceAccess:
        return VoiceAccess()
