import asyncio

import pytest
from dishka import make_async_container
from ioc.discord_access import (
    SyntheticAccess,
    SyntheticAccessProvider,
)

from bootstrap.ioc.container import create_container
from bootstrap.ioc.providers.bootstrap.settings import SettingsProvider
from bootstrap.ioc.providers.modules.discord.access import DiscordAccessProvider
from modules.discord.application.api import (
    ReadableSourcesCm,
    ReadableSourcesUc,
    Source,
)
from modules.discord.application.interfaces.history_access import IHistoryAccess

from .history import (
    Message,
    bot_history,
    gallery,
    history,
    lobby,
    private_thread,
    reader_history,
    staff,
)


@pytest.mark.parametrize(
    ("reader", "expected", "messages"),
    [
        (101, {lobby, gallery, private_thread}, {1, 2, 3, 4, 6, 7, 8}),
        (102, {lobby, gallery, staff}, {1, 2, 3, 4, 5, 7, 8}),
        (103, set[Source](), set[int]()),
    ],
)
def test_history_scope(
    monkeypatch: pytest.MonkeyPatch,
    reader: int,
    expected: set[Source],
    messages: set[int],
) -> None:
    monkeypatch.setenv("DISCORD__READER_ID", str(reader))

    monkeypatch.setenv(
        "DISCORD__SOURCES",
        '{"10":[11,12,13,14,15],"20":[21]}',
    )

    asyncio.run(
        _check_scope(
            expected=expected,
            messages=messages,
        ),
    )


async def _check_scope(
    *,
    expected: set[Source],
    messages: set[int],
) -> None:
    access = SyntheticAccess(
        bot=bot_history.copy(),
        readers=reader_history.copy(),
    )

    container = make_async_container(
        SettingsProvider(),
        DiscordAccessProvider(),
        SyntheticAccessProvider(),
        context={IHistoryAccess: access},
    )

    try:
        async with container() as request:
            uc = await request.get(ReadableSourcesUc)
            result = await uc.act(command=ReadableSourcesCm())
            assert result.sources == expected

            assert {
                event.id
                for event in history
                if isinstance(event, Message) and event.source in result.sources
            } == messages

            forged = Source(
                guild_id=20,
                channel_id=lobby.channel_id,
            )

            denied = ReadableSourcesCm(sources=frozenset({forged}))
            assert not (await uc.act(command=denied)).sources
            empty = ReadableSourcesCm(sources=frozenset())
            assert not (await uc.act(command=empty)).sources

            filtered = ReadableSourcesCm(sources=frozenset({lobby, forged}))
            narrowed = await uc.act(command=filtered)
            assert narrowed.sources == expected & {lobby}

            access.bot.remove(lobby)
            assert not (await uc.act(command=filtered)).sources

            access.bot.add(lobby)
            access.readers.clear()
            assert not (await uc.act(command=ReadableSourcesCm())).sources

    finally:
        await container.close()


def test_disconnected_bot_denies_configured_reader(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DISCORD__READER_ID", "101")
    monkeypatch.setenv("DISCORD__SOURCES", '{"10":[11]}')
    asyncio.run(_check_disconnected())


async def _check_disconnected() -> None:
    container = create_container()

    try:
        async with container() as request:
            uc = await request.get(ReadableSourcesUc)
            assert not (await uc.act(command=ReadableSourcesCm())).sources

    finally:
        await container.close()
