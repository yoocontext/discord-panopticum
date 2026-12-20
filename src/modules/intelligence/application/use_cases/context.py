from dataclasses import dataclass

from modules.discord.application.api import (
    Period,
    Source,
    SurroundingsCm,
    SurroundingsUc,
)
from modules.intelligence.application.contracts.context import ContextLine
from modules.intelligence.application.services.context import assemble
from seedwork.application.command import BaseCm
from seedwork.application.result import BaseRs
from seedwork.application.use_case import BaseUc


@dataclass(frozen=True, slots=True, kw_only=True)
class ContextCm(BaseCm):
    source: Source
    message_id: int
    period: Period | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ContextRs(BaseRs):
    lines: tuple[ContextLine, ...] = ()
    missing_parent: bool = False
    incomplete: bool = True


@dataclass(kw_only=True)
class ContextUc(BaseUc[ContextCm, ContextRs]):
    _surroundings: SurroundingsUc

    async def act(
        self,
        *,
        command: ContextCm,
    ) -> ContextRs:
        result = await self._surroundings.act(
            command=SurroundingsCm(
                source=command.source,
                message_id=command.message_id,
                period=command.period,
            )
        )
        window = result.window

        if window is None:
            return ContextRs()

        return ContextRs(
            lines=assemble(
                source=command.source,
                window=window,
            ),
            missing_parent=window.original.reply_to_id is not None
            and window.parent is None,
            incomplete=window.incomplete,
        )
