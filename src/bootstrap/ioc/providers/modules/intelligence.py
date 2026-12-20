import asyncio
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dishka import (
    AsyncContainer,
    Provider,
    Scope,
    provide,  # pyright: ignore[reportUnknownVariableType]
)
from sqlalchemy.ext.asyncio import AsyncSession

from bootstrap.background.analytics import AnalyticsScheduler
from bootstrap.background.embeddings import EmbeddingScheduler
from bootstrap.settings import Settings
from modules.intelligence.application.api import (
    AnalyticsUc,
    BuildUc,
    ContextUc,
    IndexUc,
    SearchUc,
    Source,
)
from modules.intelligence.application.contracts.analytics import AnalyticsPolicy
from modules.intelligence.application.contracts.embedding import Profile
from modules.intelligence.application.interfaces.encoder import IEncoder
from modules.intelligence.application.interfaces.queries.analytics import (
    IAnalytics,
)
from modules.intelligence.application.interfaces.queries.embeddings import (
    IEmbeddings,
)
from modules.intelligence.application.interfaces.queries.excerpts import (
    IExcerpts,
)
from modules.intelligence.application.interfaces.queries.months import IMonths
from modules.intelligence.application.interfaces.queries.personal import (
    IPersonal,
)
from modules.intelligence.application.interfaces.queries.review import IReview
from modules.intelligence.application.interfaces.queries.selection import (
    ISelectionQueries,
)
from modules.intelligence.application.interfaces.queries.topics import ITopics
from modules.intelligence.application.interfaces.queries.turns import ITurns
from modules.intelligence.application.services.snapshots import Snapshots
from modules.intelligence.application.use_cases.label import Editor, LabelUc
from modules.intelligence.application.use_cases.selection import SelectionUc
from modules.intelligence.infra.embedding.gemma import Gemma
from modules.intelligence.infra.embedding.media import Decoder
from modules.intelligence.infra.queries.analytics import Analytics
from modules.intelligence.infra.queries.embeddings import Embeddings
from modules.intelligence.infra.queries.excerpts import Excerpts
from modules.intelligence.infra.queries.months import Months
from modules.intelligence.infra.queries.personal import PersonalQueries
from modules.intelligence.infra.queries.review import ReviewQueries
from modules.intelligence.infra.queries.selection import SelectionQueries
from modules.intelligence.infra.queries.topics import Topics
from modules.intelligence.infra.queries.turns import Turns


class IntelligenceProvider(Provider):
    scope = Scope.REQUEST
    personal = provide(PersonalQueries, provides=IPersonal)
    analytics = provide(Analytics, provides=IAnalytics)
    report = provide(AnalyticsUc)
    review = provide(ReviewQueries, provides=IReview)
    label = provide(LabelUc)

    @provide(scope=Scope.APP)
    def editor(self, settings: Settings) -> Editor:
        return Editor(
            reader=settings.discord.reader_id
            if settings.mcp.edit_topics
            else None
        )

    build = provide(BuildUc)
    months = provide(Months, provides=IMonths)
    topics = provide(Topics, provides=ITopics)
    turns = provide(Turns, provides=ITurns)

    @provide
    def excerpts(self, settings: Settings, session: AsyncSession) -> IExcerpts:
        return Excerpts(
            session=session,
            samples=settings.analytics.samples,
            width=settings.analytics.excerpt_turns,
            budget=settings.analytics.turn_bytes,
        )

    @provide(scope=Scope.APP)
    def analytics_policy(self, settings: Settings) -> AnalyticsPolicy:
        return AnalyticsPolicy(
            sources=frozenset(
                Source(
                    guild_id=g,
                    channel_id=c,
                )
                for g, ids in settings.mcp.sources.items()
                for c in ids
            ),
            days=min(
                settings.analytics.days, settings.discord.retention_days or 0
            ),
            synthetic_guilds=settings.analytics.synthetic_guilds,
            interest_similarity=settings.analytics.interest_similarity,
            min_author_turns=settings.analytics.min_author_turns,
            topic_similarity=settings.analytics.topic_similarity,
            single_similarity=settings.analytics.single_similarity,
            single_contrast=settings.analytics.single_contrast,
            topic_contrast=settings.analytics.topic_contrast,
            topic_background=settings.analytics.topic_background,
            discussion_ms=settings.analytics.discussion_ms,
            discussion_similarity=settings.analytics.discussion_similarity,
            direction_words=settings.analytics.direction_words,
            direction_similarity=settings.analytics.direction_similarity,
            direction_support=settings.analytics.direction_support,
            neighbors=settings.analytics.neighbors,
            turn_ms=settings.analytics.turn_ms,
            batch=settings.analytics.batch,
            enabled=settings.analytics.enabled,
        )

    @provide(scope=Scope.APP)
    def analytics_scheduler(
        self, container: AsyncContainer, settings: Settings
    ) -> AnalyticsScheduler:
        return AnalyticsScheduler(
            container=container,
            guilds=tuple(settings.mcp.sources),
            interval=settings.analytics.interval,
            pause=settings.analytics.pause,
        )

    selection = provide(SelectionUc)
    points = provide(SelectionQueries, provides=ISelectionQueries)

    @provide(scope=Scope.APP)
    def snapshots(self, settings: Settings) -> Snapshots:
        config = settings.mcp

        return Snapshots(
            ttl=config.ttl,
            capacity=config.capacity,
            limit=config.max_messages,
        )

    search = provide(SearchUc)
    context = provide(ContextUc)
    index = provide(IndexUc)
    queries = provide(
        Embeddings,
        provides=IEmbeddings,
        scope=Scope.REQUEST,
    )

    @provide(scope=Scope.APP)
    def scheduler(
        self,
        container: AsyncContainer,
        settings: Settings,
    ) -> EmbeddingScheduler:
        config = settings.embedding

        return EmbeddingScheduler(
            container=container,
            interval=config.interval,
            capacity=config.page_size if config.enabled else 0,
        )

    @provide(scope=Scope.APP)
    def profile(
        self,
        settings: Settings,
    ) -> Profile:
        config = settings.embedding
        sources = frozenset(
            Source(
                guild_id=g,
                channel_id=c,
            )
            for g, channels in config.sources.items()
            for c in channels
        )
        base = f"message_search/v1/{config.revision}/768"
        image = f"{base}/70/{config.max_pixels}/{config.max_bytes}"

        return Profile(
            enabled=config.enabled,
            sources=sources,
            text_key=f"{base}/tokens/{config.tokens}",
            image_key=image,
            video_key=f"{image}/mean/{config.frames}/{config.max_seconds}",
            page_size=config.page_size,
            media_concurrency=config.media_concurrency,
            max_bytes=config.max_bytes,
        )

    @provide(scope=Scope.APP)
    def decoder(
        self,
        settings: Settings,
    ) -> Decoder:
        config = settings.embedding

        return Decoder(
            max_pixels=config.max_pixels,
            max_seconds=config.max_seconds,
            frames=config.frames,
            timeout=config.timeout,
        )

    @provide(scope=Scope.APP)
    async def encoder(
        self,
        settings: Settings,
        decoder: Decoder,
    ) -> AsyncIterator[IEncoder]:
        config = settings.embedding
        executor = ThreadPoolExecutor(max_workers=1)

        try:
            yield Gemma(
                path=Path(config.model).expanduser(),
                device=config.device,
                tokens=config.tokens,
                decoder=decoder,
                executor=executor,
            )

        finally:
            await asyncio.to_thread(executor.shutdown, cancel_futures=True)
