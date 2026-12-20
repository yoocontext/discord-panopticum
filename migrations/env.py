import asyncio

from alembic import context
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from bootstrap.ioc.container import create_container


def migrate(
    connection: Connection,
) -> None:
    context.configure(connection=connection)

    with context.begin_transaction():
        context.run_migrations()


async def run() -> None:
    container = create_container()

    try:
        engine = await container.get(AsyncEngine)

        async with engine.connect() as connection:
            await connection.run_sync(migrate)

    finally:
        await container.close()


asyncio.run(run())
