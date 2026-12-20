from dataclasses import dataclass
from enum import StrEnum

from modules.discord.application.api import Record


class Reason(StrEnum):
    ORIGINAL = "original"
    UTTERANCE = "utterance"
    NEIGHBOR = "neighbor"
    PARENT = "parent"
    REPLY = "reply"


@dataclass(frozen=True, slots=True, kw_only=True)
class ContextLine:
    record: Record
    reasons: frozenset[Reason]
