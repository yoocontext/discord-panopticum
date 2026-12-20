from dataclasses import dataclass
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.api import (
    ReadableSourcesCm,
    ReadableSourcesUc,
)
from modules.intelligence.application.contracts.analytics import (
    AnalyticsPolicy,
    Publication,
)
from modules.intelligence.application.contracts.embedding import Profile
from modules.intelligence.application.interfaces.queries.analytics import (
    IAnalytics,
)
from modules.intelligence.application.interfaces.queries.review import IReview
from seedwork.application.command import BaseCm
from seedwork.application.result import BaseRs
from seedwork.application.use_case import BaseUc


@dataclass(frozen=True, slots=True, kw_only=True)
class Editor:
    reader: int | None


@dataclass(frozen=True, slots=True, kw_only=True)
class LabelCm(BaseCm):
    direction: bool = False
    guild_id: int
    topic: int
    expected: int
    action: Literal["label", "mixed", "defer"]
    title: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class LabelRs(BaseRs):
    revision: int | None
    status: str


@dataclass(kw_only=True)
class LabelUc(BaseUc[LabelCm, LabelRs]):
    _editor: Editor
    _access: ReadableSourcesUc
    _profile: Profile
    _policy: AnalyticsPolicy
    _queries: IAnalytics
    _review: IReview
    _session: AsyncSession

    async def act(
        self,
        *,
        command: LabelCm,
    ) -> LabelRs:
        reader = self._editor.reader

        if reader is None:
            raise PermissionError

        title = command.title.strip() if command.title is not None else None

        if (command.action == "label") != (title is not None) or title == "":
            raise ValueError

        status = {
            "label": "labelled",
            "mixed": "mixed",
            "defer": "deferred",
        }[command.action]
        access = ReadableSourcesCm(
            sources=frozenset(
                s
                for s in self._policy.sources
                if s.guild_id == command.guild_id
            )
        )
        sources = (await self._access.act(command=access)).sources

        if not sources:
            raise PermissionError

        publication = Publication(
            guild_id=command.guild_id,
            sources=sources,
            profile=self._profile.text_key,
            algorithm=self._policy.algorithm,
        )

        async with self._session.begin():
            build = await self._queries.find(publication=publication)

            if build is None or not await self._queries.ready(
                build=build,
                version=self._policy.direction_version,
            ):
                raise PermissionError

            revision = await self._review.decide(
                build=build,
                topic=command.topic,
                expected=command.expected,
                status=status,
                title=title,
                editor=reader,
                direction=command.direction,
            )

            if sources != (await self._access.act(command=access)).sources:
                raise PermissionError

        return LabelRs(
            revision=revision,
            status=status,
        )
