from typing import Protocol

from modules.intelligence.application.contracts.analytics import AnalyticsPolicy


class ITopics(Protocol):
    async def match(
        self,
        *,
        build: int,
        policy: AnalyticsPolicy,
    ) -> int: ...
