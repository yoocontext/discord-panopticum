import asyncio
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.api import (
    CatalogCm,
    CatalogUc,
    MediaCm,
    MediaUc,
)
from modules.intelligence.application.contracts.embedding import (
    Encoded,
    FileKind,
    Page,
    Part,
    Profile,
    SemanticUnavailableError,
    Source,
)
from modules.intelligence.application.interfaces.encoder import (
    IEncoder,
    InvalidMediaError,
)
from modules.intelligence.application.interfaces.queries.embeddings import (
    IEmbeddings,
)
from seedwork.application.command import BaseCm
from seedwork.application.result import BaseRs
from seedwork.application.use_case import BaseUc


@dataclass(frozen=True, slots=True, kw_only=True)
class IndexCm(BaseCm):
    hint: tuple[int, int] | None = None
    related: frozenset[int] = frozenset()


@dataclass(frozen=True, slots=True, kw_only=True)
class IndexRs(BaseRs):
    done: bool
    saved: int = 0
    failed: int = 0


@dataclass(kw_only=True)
class IndexUc(BaseUc[IndexCm, IndexRs]):
    _catalog: CatalogUc
    _media: MediaUc
    _profile: Profile
    _queries: IEmbeddings
    _encoder: IEncoder
    _session: AsyncSession

    async def act(
        self,
        *,
        command: IndexCm,
    ) -> IndexRs:
        if not self._profile.enabled:
            raise SemanticUnavailableError()

        page = await self._page(command=command)
        saved = 0
        values = await self._encode(pending=page.pending)

        if values:
            saved = await self._publish(
                sources=frozenset(v.part.source for v in values),
                values=values,
            )

        if command.hint is None:
            async with self._session.begin():
                await self._queries.advance(cursor=page.cursor)

        return IndexRs(
            done=page.cursor is None,
            saved=saved,
            failed=sum(
                v.failure is not None and v.failure != "empty" for v in values
            ),
        )

    async def _page(
        self,
        *,
        command: IndexCm,
    ) -> Page:
        ids: frozenset[int] = frozenset()

        if command.hint is None:
            async with self._session.begin():
                cursor = await self._queries.position()

        else:
            cursor = command.hint
            ids = command.related | {cursor[1]}

        # channel IDs are globally unique and lead the scan's ordering
        for source in sorted(self._profile.sources, key=lambda s: s.channel_id):
            if source.channel_id < cursor[0] or (
                ids and source.channel_id != cursor[0]
            ):
                continue

            access = await self._catalog.act(
                command=CatalogCm(sources=frozenset({source})),
            )

            if access.catalog is None:
                continue

            async with self._session.begin():
                page = await self._queries.page(
                    catalog=access.catalog,
                    profile=self._profile,
                    cursor=cursor,
                    ids=ids,
                )

            if page.cursor is not None:
                return page

        return Page(
            pending=(),
            cursor=None,
        )

    async def _publish(
        self,
        *,
        sources: frozenset[Source],
        values: list[Encoded],
    ) -> int:
        access = await self._catalog.act(command=CatalogCm(sources=sources))

        if access.catalog is None:
            return 0

        async with self._session.begin():
            return await self._queries.save(
                catalog=access.catalog,
                profile=self._profile,
                values=values,
            )

    async def _encode(
        self,
        *,
        pending: tuple[Part, ...],
    ) -> list[Encoded]:
        texts = [
            p for p in pending if p.attachment_id is None and p.content.strip()
        ]
        files = [p for p in pending if p.attachment_id is not None]
        values = [
            Encoded(part=p, failure="empty")
            for p in pending
            if p.attachment_id is None and not p.content.strip()
        ]
        limit = asyncio.Semaphore(self._profile.media_concurrency)

        try:
            async with asyncio.TaskGroup() as group:
                batch = group.create_task(self._texts(parts=texts))
                media = [
                    group.create_task(self._visual(part=part, limit=limit))
                    for part in files
                ]

        except* SemanticUnavailableError as errors:
            raise SemanticUnavailableError() from errors

        values.extend(batch.result())
        values.extend(task.result() for task in media)

        return values

    async def _texts(
        self,
        *,
        parts: list[Part],
    ) -> list[Encoded]:
        if not parts:
            return []

        vectors = await self._encoder.texts(
            texts=[p.content for p in parts],
            query=False,
        )

        return [
            Encoded(
                part=p,
                vector=v,
            )
            for p, v in zip(parts, vectors, strict=True)
        ]

    async def _visual(
        self,
        *,
        part: Part,
        limit: asyncio.Semaphore,
    ) -> Encoded:
        assert part.attachment_id is not None

        async with limit:
            return await self._attachment(
                part=part,
                attachment_id=part.attachment_id,
            )

    async def _attachment(
        self,
        *,
        part: Part,
        attachment_id: int,
    ) -> Encoded:
        if part.kind not in (FileKind.IMAGE, FileKind.VIDEO):
            return Encoded(
                part=part,
                failure="unsupported",
            )

        if part.size > self._profile.max_bytes:
            return Encoded(
                part=part,
                failure="size",
            )

        file = await self._media.act(
            command=MediaCm(
                source=part.source,
                message_id=part.message_id,
                attachment_id=attachment_id,
                size=part.size,
                budget=self._profile.max_bytes,
            )
        )

        if file.data is None:
            return Encoded(
                part=part,
                failure="unavailable",
            )

        try:
            vector = await self._encoder.visual(
                data=file.data,
                video=part.kind == FileKind.VIDEO,
            )

        except InvalidMediaError:
            return Encoded(
                part=part,
                failure="decode",
            )

        return Encoded(
            part=part,
            vector=vector,
        )
