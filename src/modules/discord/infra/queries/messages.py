from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import (
    RowMapping,
    text,
)
from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.contracts.history import (
    Attachment,
    Message,
    Origin,
)
from modules.discord.application.contracts.sources import Source
from modules.discord.application.interfaces.queries.history import Snapshot
from modules.discord.infra.queries.mappers import history as mapper


@dataclass(kw_only=True)
class MessageQueries:
    session: AsyncSession

    async def messages(
        self,
        *,
        source: Source,
        before_id: int | None,
        limit: int,
        since_id: int,
    ) -> tuple[Message, ...]:
        rows = await self.session.execute(
            text("""
            SELECT m.*, p.message_id IS NOT NULL AS pinned
            FROM discord.message m
            LEFT JOIN discord.message_pin p USING(channel_id,message_id)
            WHERE m.channel_id=:c AND m.message_id>=:lo
              AND (CAST(:hi AS bigint) IS NULL OR m.message_id < :hi)
            ORDER BY m.message_id DESC LIMIT :n
        """),
            dict(
                c=source.channel_id,
                lo=since_id,
                hi=before_id,
                n=limit,
            ),
        )

        return await self._with_files(
            channel=source.channel_id,
            rows=list(rows.mappings()),
        )

    async def _with_files(
        self,
        *,
        channel: int,
        rows: list[RowMapping],
    ) -> tuple[Message, ...]:
        if not rows:
            return ()

        files: dict[int, list[Attachment]] = defaultdict(list)

        result = await self.session.execute(
            text("""
            SELECT * FROM discord.attachment WHERE channel_id=:c
            AND message_id=ANY(CAST(:ids AS bigint[])) ORDER BY attachment_id
        """),
            dict(
                c=channel,
                ids=[r["message_id"] for r in rows],
            ),
        )

        for row in result.mappings():
            files[row["message_id"]].append(mapper.attachment(row=row))

        return tuple(
            mapper.message(
                row=r,
                files=tuple(files[r["message_id"]]),
            )
            for r in rows
        )

    async def snapshot(
        self,
        *,
        source: Source,
        ids: list[int],
    ) -> Snapshot:
        params = dict(
            c=source.channel_id,
            ids=ids,
        )

        rows = await self.session.execute(
            text("""
            SELECT m.*, p.message_id IS NOT NULL AS pinned
            FROM discord.message m LEFT JOIN discord.message_pin p
            USING(channel_id,message_id) WHERE m.channel_id=:c
            AND m.message_id=ANY(CAST(:ids AS bigint[]))
        """),
            params,
        )

        messages = await self._with_files(
            channel=source.channel_id,
            rows=list(rows.mappings()),
        )

        changes = await self.session.execute(
            text("""
            SELECT DISTINCT ON(message_id) message_id,revision,kind
            FROM discord.message_change WHERE channel_id=:c
            AND message_id=ANY(CAST(:ids AS bigint[]))
            ORDER BY message_id,revision DESC
        """),
            params,
        )

        latest = list(changes.mappings())

        return Snapshot(
            messages={m.message_id: m for m in messages},
            revisions={r["message_id"]: r["revision"] for r in latest},
            deleted=frozenset(
                r["message_id"] for r in latest if r["kind"] == 2
            ),
        )

    async def write(
        self,
        *,
        source: Source,
        messages: tuple[Message, ...],
        deleted: frozenset[int],
        revisions: dict[int, int],
        origin: Origin,
        at: datetime,
    ) -> None:
        channel = source.channel_id

        if deleted:
            await self.session.execute(
                text("""
                DELETE FROM discord.message WHERE channel_id=:c
                AND message_id=ANY(CAST(:ids AS bigint[]))
            """),
                dict(
                    c=channel,
                    ids=list(deleted),
                ),
            )

        if messages:
            await self._store(
                channel=channel,
                messages=messages,
                origin=origin,
                at=at,
            )

        if revisions:
            edited = {m.message_id: m.edited_at for m in messages}

            await self.session.execute(
                text("""
                INSERT INTO discord.message_change
                (channel_id,message_id,revision,kind,source,observed_at,edited_at)
                VALUES(:c,:id,:rev,:kind,:origin,:at,:edited)
            """),
                [
                    dict(
                        c=channel,
                        id=i,
                        rev=rev,
                        kind=2 if i in deleted else 1,
                        origin=int(origin),
                        at=at,
                        edited=edited.get(i),
                    )
                    for i, rev in revisions.items()
                ],
            )

    async def _store(
        self,
        *,
        channel: int,
        messages: tuple[Message, ...],
        origin: Origin,
        at: datetime,
    ) -> None:
        await self.session.execute(
            text("""
            INSERT INTO discord.message
            (channel_id,message_id,author_id,first_seen_at,edited_at,
             reply_to_id,kind,first_source,content)
            VALUES(:c,:id,:author,:at,:edited,:reply,:kind,:origin,:content)
            ON CONFLICT(channel_id,message_id) DO UPDATE SET
            edited_at=excluded.edited_at,content=excluded.content
        """),
            [
                dict(
                    c=channel,
                    id=m.message_id,
                    author=m.author_id,
                    at=at,
                    edited=m.edited_at,
                    reply=m.reply_to_id,
                    kind=m.kind,
                    origin=int(origin),
                    content=m.content,
                )
                for m in messages
            ],
        )

        await self.session.execute(
            text("""
            DELETE FROM discord.attachment WHERE channel_id=:c
            AND message_id=ANY(CAST(:ids AS bigint[]))
            AND NOT EXISTS (
                SELECT FROM unnest(CAST(:owner AS bigint[]),
                    CAST(:keep AS bigint[])) kept(mid,aid)
                WHERE (kept.mid,kept.aid)=(message_id,attachment_id)
            )
        """),
            dict(
                c=channel,
                ids=[m.message_id for m in messages],
                owner=[
                    m.message_id for m in messages for _ in m.attachments or ()
                ],
                keep=[
                    a.attachment_id
                    for m in messages
                    for a in m.attachments or ()
                ],
            ),
        )

        files = [
            dict(
                c=channel,
                id=m.message_id,
                file=a.attachment_id,
                name=a.filename,
                kind=int(a.kind),
                size=a.size,
            )
            for m in messages
            for a in m.attachments or ()
        ]

        if files:
            await self.session.execute(
                text("""
                INSERT INTO discord.attachment
                (channel_id,message_id,attachment_id,filename,kind,size)
                VALUES(:c,:id,:file,:name,:kind,:size)
                ON CONFLICT(channel_id,message_id,attachment_id)
                DO UPDATE SET filename=excluded.filename,kind=excluded.kind,
                    size=excluded.size
            """),
                files,
            )

        pins = [
            dict(
                c=channel,
                id=m.message_id,
            )
            for m in messages
            if m.pinned
        ]

        if pins:
            await self.session.execute(
                text("""
                INSERT INTO discord.message_pin(channel_id,message_id)
                VALUES(:c,:id) ON CONFLICT DO NOTHING
            """),
                pins,
            )
