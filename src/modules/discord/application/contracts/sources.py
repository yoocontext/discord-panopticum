from dataclasses import dataclass


@dataclass(frozen=True, slots=True, kw_only=True)
class Source:
    guild_id: int
    channel_id: int


@dataclass(frozen=True, slots=True, kw_only=True)
class ReadingScope:
    reader_id: int | None
    sources: frozenset[Source]
