import subprocess
import sys
from typing import Protocol
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from bootstrap.ioc.container import create_container


class Scenario(Protocol):
    async def __call__(
        self,
        *,
        monkeypatch: pytest.MonkeyPatch,
        database: str,
    ) -> None: ...


async def isolated(
    *,
    monkeypatch: pytest.MonkeyPatch,
    scenario: Scenario,
) -> None:
    admin = create_container()
    engine = await admin.get(AsyncEngine)
    database = f"history_test_{uuid4().hex}"

    try:
        async with engine.connect() as conn:
            await conn.execution_options(isolation_level="AUTOCOMMIT")
            await conn.execute(text(f"CREATE DATABASE {database}"))

            try:
                monkeypatch.setenv("PG__DB", database)

                subprocess.run(
                    [sys.executable, "-m", "alembic", "upgrade", "head"],
                    check=True,
                )

                await scenario(
                    monkeypatch=monkeypatch,
                    database=database,
                )

            finally:
                await conn.execute(text(f"DROP DATABASE {database}"))

    finally:
        await admin.close()
