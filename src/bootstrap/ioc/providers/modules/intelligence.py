from dishka import (
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType]
)

from modules.intelligence.application.api import ContextUc, SearchUc


class IntelligenceProvider(Provider):
    scope = Scope.REQUEST
    search = provide(SearchUc)
    context = provide(ContextUc)
