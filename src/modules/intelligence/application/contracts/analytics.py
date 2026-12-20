from dataclasses import dataclass
from datetime import (
    date,
    datetime,
)

from modules.discord.application.api import Source


@dataclass(frozen=True, slots=True, kw_only=True)
class Publication:
    guild_id: int
    sources: frozenset[Source]
    profile: str
    algorithm: str = "activity/v1"

    @property
    def channels(self) -> list[int]:
        ids = sorted(
            s.channel_id for s in self.sources if s.guild_id == self.guild_id
        )

        if not ids:
            raise PermissionError

        return ids


@dataclass(frozen=True, slots=True, kw_only=True)
class AnalyticsPolicy:
    sources: frozenset[Source]
    days: int
    batch: int
    enabled: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class CoverageDay:
    day: date
    built: int
    synced: bool
    gap: bool
    latest: datetime | None
    texts: int
    indexed: int
    failed: int
