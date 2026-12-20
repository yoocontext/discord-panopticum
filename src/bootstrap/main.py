import asyncio
import logging
import signal
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import uvicorn
from dishka import AsyncContainer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from bootstrap.background.analytics import AnalyticsScheduler
from bootstrap.background.discord.history_scheduler import HistoryScheduler
from bootstrap.background.discord.voice import VoiceScheduler
from bootstrap.ioc.container import create_container
from bootstrap.ioc.providers.modules.mcp import Endpoint
from bootstrap.settings import Settings
from modules.discord.delivery.api.v1.events.gateway import Bot

logger = logging.getLogger(__name__)


async def connect_gateway(
    *,
    client: Bot,
    token: str,
) -> None:
    await client.start(token, reconnect=True)

    if not client.is_closed():
        raise RuntimeError("Discord Gateway stopped unexpectedly")


@asynccontextmanager
async def discord_runtime(
    *,
    container: AsyncContainer,
) -> AsyncGenerator[None]:
    config = (await container.get(Settings)).discord

    if not config.enabled:
        yield

        return

    if not config.token or not config.reader_id or not config.retention_days:
        raise RuntimeError("Discord requires token, reader and retention days")

    scheduler = await container.get(HistoryScheduler)
    voice = await container.get(VoiceScheduler)
    client = scheduler.client

    async with asyncio.TaskGroup() as tasks:
        gateway = tasks.create_task(
            connect_gateway(
                client=client,
                token=config.token.get_secret_value(),
            ),
        )

        analytics = await container.get(AnalyticsScheduler)
        aggregation = (
            tasks.create_task(analytics.run(ready=client.is_ready))
            if (await container.get(Settings)).analytics.enabled
            else None
        )
        monitor = tasks.create_task(voice.run())
        worker = tasks.create_task(scheduler.run())
        embedding = (await container.get(Settings)).embedding
        index = (
            tasks.create_task(scheduler.embeddings.run(ready=client.is_ready))
            if embedding.enabled and embedding.sources
            else None
        )

        try:
            yield

        finally:
            if aggregation:
                aggregation.cancel()

            if index:
                index.cancel()

            monitor.cancel()
            worker.cancel()
            await client.close()
            gateway.cancel()

            for task in client.pending:
                task.cancel()

            await asyncio.gather(*client.pending, return_exceptions=True)


@asynccontextmanager
async def lifespan() -> AsyncGenerator[AsyncContainer]:
    container = create_container()

    try:
        async with container() as request:
            session = await request.get(AsyncSession)
            version = await session.scalar(
                text(
                    "SELECT extversion FROM pg_extension "
                    "WHERE extname='vector'",
                ),
            )

            if version is None:
                raise RuntimeError("Run alembic upgrade head to enable vector.")

        logger.info("PostgreSQL ready, pgvector %s", version)

        async with discord_runtime(container=container):
            yield container

    finally:
        await container.close()
        logger.info("Shutdown complete")


async def main() -> None:
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    signals = (signal.SIGINT, signal.SIGTERM)

    for sig in signals:
        loop.add_signal_handler(sig, stop.set)

    try:
        async with lifespan() as container:
            settings = await container.get(Settings)

            if settings.mcp.enabled:
                if not settings.discord.enabled or not settings.mcp.sources:
                    raise RuntimeError(
                        "MCP needs active Discord and explicit sources"
                    )

                endpoint = await container.get(Endpoint)
                server = await container.get(uvicorn.Server)

                async with endpoint.manager.run():
                    await server.serve()

            else:
                await stop.wait()

    finally:
        for sig in signals:
            loop.remove_signal_handler(sig)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
