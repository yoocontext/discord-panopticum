from dishka import (
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType]
)

from bootstrap.settings import (
    PgSettings,
    Settings,
)


class SettingsProvider(Provider):
    scope = Scope.APP

    @provide
    def settings(self) -> Settings:
        return Settings()

    @provide
    def pg(
        self,
        settings: Settings,
    ) -> PgSettings:
        return settings.pg
