import asyncio

import pytest
from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    literal,
    select,
)
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
)

from bootstrap.main import lifespan


def test_vector_roundtrip_across_request_scopes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DISCORD__ENABLED", "false")
    asyncio.run(_check_session_scope())


async def _check_session_scope() -> None:
    async with lifespan() as container:
        engine = await container.get(AsyncEngine)
        vector = [1.0] + [0.0] * 767
        statement = select(literal(vector, type_=VECTOR(768)))

        async with container() as request:
            session = await request.get(AsyncSession)
            assert await request.get(AsyncSession) is session
            assert session.bind is engine
            assert await session.scalar(statement) == vector

        assert not session.in_transaction()

        async with container() as other_request:
            other = await other_request.get(AsyncSession)
            assert other is not session
            assert other.bind is engine
            assert await other.scalar(statement) == vector
