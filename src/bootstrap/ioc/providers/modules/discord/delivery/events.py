from collections.abc import AsyncIterator

from dishka import (
    AsyncContainer,
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType]
)

from bootstrap.background.discord.history_scheduler import HistoryScheduler
from bootstrap.background.discord.voice import VoiceScheduler
from bootstrap.background.embeddings import EmbeddingScheduler
from bootstrap.settings import Settings
from modules.discord.application.contracts.sources import ReadingScope
from modules.discord.application.services.schedule import Schedule
from modules.discord.delivery.api.v1.events.gateway import Bot
from modules.discord.delivery.api.v1.events.handlers.messages import (
    MessageHandler,
)
from modules.discord.delivery.api.v1.events.handlers.voice import (
    VoiceFeed,
    VoiceHandler,
)
from modules.discord.infra.sdk.history import DiscordHistory


class DiscordEventsProvider(Provider):
    scope = Scope.APP
    voice_handler = provide(VoiceHandler)

    @provide
    def feed(
        self,
        handler: VoiceHandler,
    ) -> VoiceFeed:
        return VoiceFeed(handler=handler)

    @provide
    def messages(
        self,
        container: AsyncContainer,
        embeddings: EmbeddingScheduler,
    ) -> MessageHandler:
        return MessageHandler(
            container=container,
            embeddings=embeddings,
        )

    @provide
    def voice_scheduler(
        self,
        client: Bot,
        history: DiscordHistory,
        settings: Settings,
    ) -> VoiceScheduler:
        return VoiceScheduler(
            client=client,
            history=history,
            interval=settings.discord.check_seconds,
            idle=settings.discord.idle_seconds,
        )

    @provide
    async def client(
        self,
        settings: Settings,
        scope: ReadingScope,
        schedule: Schedule,
        messages: MessageHandler,
        voice: VoiceFeed,
    ) -> AsyncIterator[Bot]:
        client = Bot(
            scope=scope,
            schedule=schedule,
            messages=messages,
            voice=voice,
            content=settings.discord.message_content,
            timeout=settings.discord.rate_limit_timeout,
        )

        try:
            yield client

        finally:
            await client.close()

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
