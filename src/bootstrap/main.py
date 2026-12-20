import asyncio
import logging
import signal
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from dishka import AsyncContainer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from bootstrap.ioc.container import create_container

logger = logging.getLogger(__name__)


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
        async with lifespan():
            await stop.wait()

    finally:
        for sig in signals:
            loop.remove_signal_handler(sig)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
