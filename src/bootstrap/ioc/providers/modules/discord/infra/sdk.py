from collections.abc import AsyncIterator

from dishka import (
    AsyncContainer,
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType]
)

from bootstrap.background.discord.history_scheduler import (
    EventSink,
    HistoryScheduler,
)
from bootstrap.background.discord.voice import (
    VoiceScheduler,
    VoiceSink,
)
from bootstrap.background.embeddings import EmbeddingScheduler
from bootstrap.settings import Settings
from modules.discord.application.contracts.sources import ReadingScope
from modules.discord.application.interfaces.history import IHistory
from modules.discord.application.interfaces.history_access import IHistoryAccess
from modules.discord.application.services.schedule import (
    Policy,
    Schedule,
)
from modules.discord.infra.sdk.client import Bot
from modules.discord.infra.sdk.history import DiscordHistory
from modules.discord.infra.sdk.voice import VoiceFeed


class DiscordSdkProvider(Provider):
    scope = Scope.APP
    sink = provide(EventSink)
    voice_sink = provide(VoiceSink)

    @provide
    def feed(
        self,
        sink: VoiceSink,
    ) -> VoiceFeed:
        return VoiceFeed(save=sink)

    @provide
    def voice_scheduler(
        self,
        client: Bot,
        history: IHistory,
        settings: Settings,
    ) -> VoiceScheduler:
        return VoiceScheduler(
            client=client,
            history=history,
            interval=settings.discord.check_seconds,
            idle=settings.discord.idle_seconds,
        )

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
    async def client(
        self,
        settings: Settings,
        scope: ReadingScope,
        schedule: Schedule,
        sink: EventSink,
        voice: VoiceFeed,
    ) -> AsyncIterator[Bot]:
        client = Bot(
            scope=scope,
            schedule=schedule,
            observe=sink,
            voice=voice,
            content=settings.discord.message_content,
            timeout=settings.discord.rate_limit_timeout,
        )

        try:
            yield client

        finally:
            await client.close()

    @provide
    def history(
        self,
        client: Bot,
    ) -> DiscordHistory:
        return DiscordHistory(client=client)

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

    @provide
    def scheduler(
        self,
        container: AsyncContainer,
        client: Bot,
        settings: Settings,
        embeddings: EmbeddingScheduler,
    ) -> HistoryScheduler:
        return HistoryScheduler(
            embeddings=embeddings,
            container=container,
            client=client,
            idle=settings.discord.idle_seconds,
        )
