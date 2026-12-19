import asyncio

from dishka import make_async_container
from sqlalchemy.ext.asyncio import AsyncSession

from bootstrap.ioc.providers.seedwork.infra.alchemy import AlchemyProvider
from bootstrap.settings import PgSettings


def test_session_is_shared_only_within_one_request() -> None:
    asyncio.run(_check_session_scope())


async def _check_session_scope() -> None:
    container = make_async_container(
        AlchemyProvider(),
        context={PgSettings: PgSettings()},
    )

    try:
        async with container() as request:
            session = await request.get(AsyncSession)
            assert await request.get(AsyncSession) is session

        async with container() as other_request:
            assert await other_request.get(AsyncSession) is not session

    finally:
        await container.close()
