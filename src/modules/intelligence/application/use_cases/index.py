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

        sources = self._profile.sources

        if command.hint is not None:
            channel, _ = command.hint
            sources = frozenset(s for s in sources if s.channel_id == channel)

        access = await self._catalog.act(command=CatalogCm(sources=sources))

        if access.catalog is None:
            return IndexRs(done=True)

        async with self._session.begin():
            page = await self._queries.page(
                catalog=access.catalog,
                profile=self._profile,
                hint=command.hint,
            )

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
        values: list[Encoded] = []

        if texts:
            vectors = await self._encoder.texts(
                texts=[p.content for p in texts],
                query=False,
            )
            values.extend(
                Encoded(
                    part=p,
                    vector=v,
                )
                for p, v in zip(texts, vectors, strict=True)
            )

        for part in pending:
            if part.attachment_id is not None:
                values.append(
                    await self._visual(
                        part=part,
                        attachment_id=part.attachment_id,
                    )
                )

            elif not part.content.strip():
                values.append(
                    Encoded(
                        part=part,
                        failure="empty",
                    )
                )

        return values

    async def _visual(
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
