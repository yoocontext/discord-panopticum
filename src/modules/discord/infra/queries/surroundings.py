from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.contracts.history import (
    Message,
    State,
)
from modules.discord.application.contracts.search import Surroundings
from modules.discord.application.contracts.sources import Source
from modules.discord.application.contracts.statistics import Period
from modules.discord.infra.queries.bounds import bounds
from modules.discord.infra.queries.mappers import search as mapper

details = """
    EXISTS (SELECT FROM discord.message_pin p WHERE
        (p.channel_id,p.message_id)=(m.channel_id,m.message_id)) pinned,
    ARRAY(SELECT to_jsonb(a) FROM discord.attachment a WHERE
        (a.channel_id,a.message_id)=(m.channel_id,m.message_id)
        ORDER BY a.attachment_id) files
"""


@dataclass(kw_only=True)
class WindowQueries:
    session: AsyncSession

    async def surroundings(
        self,
        *,
        source: Source,
        since_id: int,
        message_id: int,
        period: Period | None,
    ) -> Surroundings | None:
        lo, hi = bounds(
            period=period,
            since_id=since_id,
        )
        params: dict[str, Any] = dict(
            c=source.channel_id,
            g=source.guild_id,
            lo=lo,
            hi=hi,
            key=message_id,
        )

        rows = await self.session.execute(
            text(f"""
            SELECT m.*,{details},s.state FROM discord.message m
            JOIN discord.channel c USING(channel_id)
            LEFT JOIN discord.channel_sync s USING(channel_id)
            WHERE c.guild_id=:g AND m.channel_id=:c AND m.message_id=:key
            AND m.message_id>=:lo AND m.message_id<:hi AND m.content IS NOT NULL
        """),
            params,
        )
        row = rows.mappings().first()

        if row is None:
            return None

        anchor = mapper.message(row=row)
        before = await self._side(
            params=params,
            anchor=anchor,
            forward=False,
        )
        after = await self._side(
            params=params,
            anchor=anchor,
            forward=True,
        )
        sequence = [*reversed(before), anchor, *after]
        breaks = await self._breaks(
            channel_id=source.channel_id,
            sequence=sequence,
        )

        links = await self.session.execute(
            text(f"""
            SELECT m.*,{details} FROM discord.message m
            WHERE m.channel_id=:c AND m.message_id>=:lo AND m.message_id<:hi
                AND m.content IS NOT NULL
                AND (m.message_id=:parent OR m.reply_to_id=:key)
            ORDER BY m.message_id
        """),
            dict(params, parent=anchor.reply_to_id),
        )
        related = [mapper.message(row=r) for r in links.mappings()]
        parent = next(
            (m for m in related if m.message_id == anchor.reply_to_id), None
        )

        return Surroundings(
            original=anchor,
            before=before,
            after=after,
            parent=parent,
            replies=tuple(m for m in related if m.reply_to_id == message_id),
            breaks=breaks,
            incomplete=bool(breaks)
            or row["state"] != State.DONE
            or any(m.content is None for m in sequence),
        )

    async def _side(
        self,
        *,
        params: dict[str, Any],
        anchor: Message,
        forward: bool,
    ) -> tuple[Message, ...]:
        op, order = (">", "ASC") if forward else ("<", "DESC")
        side: list[Message] = []
        cursor = anchor.message_id
        contiguous = bool(anchor.content)

        while True:
            rows = await self.session.execute(
                text(f"""
                SELECT m.*,{details} FROM discord.message m
                WHERE m.channel_id=:c AND m.message_id {op} :cursor
                    AND m.message_id>=:lo AND m.message_id<:hi
                ORDER BY m.message_id {order} LIMIT 32
            """),
                dict(params, cursor=cursor),
            )
            page = [mapper.message(row=r) for r in rows.mappings()]

            for item in page:
                pause = abs((item.message_id >> 22) - (cursor >> 22))

                contiguous = (
                    contiguous
                    and pause <= 60000
                    and item.author_id == anchor.author_id
                    and bool(item.content)
                )

                if not contiguous and len(side) >= 2:
                    return tuple(side)

                side.append(item)
                cursor = item.message_id

                if item.content is None or (not contiguous and len(side) == 2):
                    return tuple(side)

            if len(page) < 32:
                return tuple(side)

    async def _breaks(
        self,
        *,
        channel_id: int,
        sequence: list[Message],
    ) -> frozenset[int]:
        ids = [m.message_id for m in sequence]
        rows = await self.session.scalars(
            text("""
            SELECT b FROM unnest(CAST(:left AS bigint[]),
                CAST(:right AS bigint[])) edge(a,b)
            WHERE EXISTS (
                SELECT FROM discord.message_change d WHERE d.channel_id=:c
                    AND d.kind=2 AND d.message_id>a AND d.message_id<b
            ) OR EXISTS (
                SELECT FROM discord.sync_gap g WHERE g.channel_id=:c
                    AND g.scope=1
                    AND g.from_at<=to_timestamp(((b>>22)+1420070400000)/1000.0)
                    AND (g.until_at IS NULL OR
                        g.until_at>to_timestamp(((a>>22)+1420070400000)/1000.0))
            )
        """),
            dict(
                c=channel_id,
                left=ids[:-1],
                right=ids[1:],
            ),
        )

        return frozenset(rows)
