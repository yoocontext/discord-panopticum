from dataclasses import dataclass
from datetime import datetime

from modules.discord.application.contracts.history import Channel


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Participant:
    user_id: int
    nick: str | None
    global_name: str | None = None
    username: str | None = None
    bot: bool = False


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Room:
    channel: Channel
    total: int | None = None
    people: tuple[Participant, ...] = ()
    afk: bool = False


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Frame:
    guild_id: int
    at: datetime
    rooms: tuple[Room, ...]
    restart: bool = False
    maintenance: bool = False
    named: bool = False
    updates: tuple[Participant, ...] = ()
    member_count: int | None = None
    approximate: bool = True


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class VoiceAccess:
    named_guilds: frozenset[int] = frozenset()
