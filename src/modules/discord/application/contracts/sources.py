from dataclasses import dataclass


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class Source:
    guild_id: int
    channel_id: int

    def __post_init__(self) -> None:
        if not (0 < self.guild_id < 2**63 and 0 < self.channel_id < 2**63):
            raise ValueError("Source IDs outside positive bigint range")


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class DirectoryEntry:
    source: Source
    guild: str
    channel: str | None
    kind: int
    since_id: int | None
    complete: bool


@dataclass(
    frozen=True,
    slots=True,
    kw_only=True,
)
class ReadingScope:
    reader_id: int | None
    sources: frozenset[Source]
