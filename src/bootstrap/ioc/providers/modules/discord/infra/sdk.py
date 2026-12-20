from dishka import (
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType]
)

from bootstrap.settings import Settings
from modules.discord.application.interfaces.history import IHistory
from modules.discord.application.interfaces.history_access import IHistoryAccess
from modules.discord.application.services.schedule import (
    Policy,
    Schedule,
)
from modules.discord.delivery.api.v1.events.gateway import Bot
from modules.discord.delivery.api.v1.events.mappers.messages import snapshot
from modules.discord.infra.sdk.history import DiscordHistory


class DiscordSdkProvider(Provider):
    scope = Scope.APP

    @provide
    def schedule(self) -> Schedule:
        return Schedule()

    @provide
    def policy(
        self,
        settings: Settings,
    ) -> Policy:
        config = settings.discord

        return Policy(
            retention_days=config.retention_days,
            check_seconds=config.check_seconds,
            max_retry=config.max_retry,
        )

    @provide
    def history(
        self,
        client: Bot,
    ) -> DiscordHistory:
        return DiscordHistory(
            client=client,
            snapshot=snapshot,
        )

    @provide
    def integration(
        self,
        history: DiscordHistory,
    ) -> IHistory:
        return history

    @provide
    def access(
        self,
        history: DiscordHistory,
    ) -> IHistoryAccess:
        return history
