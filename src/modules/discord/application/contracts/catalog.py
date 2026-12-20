from dataclasses import dataclass
from typing import (
    Any,
    Protocol,
)

from sqlalchemy import RowMapping

from modules.discord.application.contracts.search import Match


class MatchDecoder(Protocol):
    def __call__(
        self,
        *,
        row: RowMapping,
    ) -> Match: ...


@dataclass(frozen=True, slots=True, kw_only=True)
class Catalog:
    """Scoped SQL projection for joining derived data in the same snapshot."""

    messages: str
    parts: str
    params: dict[str, Any]
    decode: MatchDecoder
