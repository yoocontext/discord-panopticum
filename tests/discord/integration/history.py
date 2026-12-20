"""Synthetic source catalogue and ordered observations for projection tests."""

from dataclasses import dataclass

from modules.discord.application.api import Source

lobby = Source(guild_id=10, channel_id=11)
staff = Source(guild_id=10, channel_id=12)
private_thread = Source(guild_id=10, channel_id=13)
bot_blocked = Source(guild_id=10, channel_id=14)
unverified = Source(guild_id=10, channel_id=15)
gallery = Source(guild_id=20, channel_id=21)
outside_scope = Source(guild_id=20, channel_id=22)

thread_parents = {private_thread: lobby}

bot_history = {lobby, staff, private_thread, gallery, outside_scope}
reader_history = {
    101: {lobby, private_thread, gallery, bot_blocked, outside_scope},
    102: {lobby, staff, gallery, bot_blocked, outside_scope},
}


@dataclass(frozen=True, slots=True, kw_only=True)
class Message:
    source: Source
    id: int
    author_id: int
    content: str
    reply_to: int | None = None
    filename: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Edit:
    source: Source
    id: int
    content: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Delete:
    source: Source
    id: int


@dataclass(frozen=True, slots=True, kw_only=True)
class Gap:
    source: Source
    start: int
    end: int


history = (
    Message(
        source=lobby,
        id=1,
        author_id=101,
        content="Кто идёт в поход в пятницу?",
    ),
    Message(
        source=lobby,
        id=2,
        author_id=102,
        content="Когда выкладываем релиз?",
    ),
    Message(
        source=lobby,
        id=3,
        author_id=103,
        content="Я беру палатку",
        reply_to=1,
    ),
    Message(
        source=lobby,
        id=4,
        author_id=101,
        content="После тестов",
        reply_to=2,
    ),
    Message(
        source=staff,
        id=5,
        author_id=102,
        content="Закрытая смета",
    ),
    Message(
        source=private_thread,
        id=6,
        author_id=101,
        content="Координаты стоянки",
    ),
    Message(
        source=gallery,
        id=7,
        author_id=102,
        content="",
        filename="route.png",
    ),
    Edit(
        source=lobby,
        id=1,
        content="Кто идёт в поход в субботу?",
    ),
    Delete(
        source=lobby,
        id=4,
    ),
    Gap(
        source=lobby,
        start=100,
        end=160,
    ),
    Message(
        source=lobby,
        id=8,
        author_id=102,
        content="Вернулся в сеть",
    ),
)
