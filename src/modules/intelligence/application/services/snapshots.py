from dataclasses import (
    dataclass,
    field,
)
from secrets import token_urlsafe
from time import monotonic

from modules.intelligence.application.contracts.selection import Snapshot


@dataclass(kw_only=True)
class Snapshots:
    ttl: int
    capacity: int
    limit: int
    _entries: dict[str, tuple[float, Snapshot]] = field(
        default_factory=dict[str, tuple[float, Snapshot]]
    )

    def save(
        self,
        *,
        snapshot: Snapshot,
    ) -> str:
        now = monotonic()

        while self._entries:
            oldest = next(iter(self._entries))

            if (
                len(self._entries) < self.capacity
                and self._entries[oldest][0] > now
            ):
                break

            del self._entries[oldest]

        ref = token_urlsafe(18)
        self._entries[ref] = (now + self.ttl, snapshot)

        return ref

    def get(
        self,
        *,
        ref: str,
    ) -> Snapshot:
        entry = self._entries.get(ref)

        if entry is None or entry[0] <= monotonic():
            raise PermissionError

        return entry[1]
