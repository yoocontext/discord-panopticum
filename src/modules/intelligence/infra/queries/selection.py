import struct
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from modules.intelligence.application.contracts.embedding import Catalog
from modules.intelligence.application.contracts.selection import Point


@dataclass(kw_only=True)
class SelectionQueries:
    session: AsyncSession

    async def points(
        self,
        *,
        catalog: Catalog,
        ids: frozenset[int] | None,
        contains: str | None,
        limit: int,
        channels: list[int],
        profile: str,
        before: int | None,
    ) -> list[Point]:
        rows = await self.session.execute(
            text(f"""
            WITH messages AS NOT MATERIALIZED ({catalog.messages}),
            page AS MATERIALIZED (
                SELECT * FROM messages m
                WHERE (:all_ids OR message_id=ANY(CAST(:selected AS bigint[])))
                  AND message_id < :before
                  AND strpos(content,:needle)>0
                ORDER BY message_id DESC LIMIT :n
            )
            SELECT m.*,0 AS score,true AS text_match,NULL AS file_ids,
                vector_send(e.embedding) AS vec,
                sha256(convert_to(jsonb_build_array(
                  m.content,m.edited_at,m.pinned,m.files,m.reply_to_id,
                  m.author_id,m.channel_id
                )::text,'UTF8')
                    || coalesce(vector_send(e.embedding),''::bytea)) stamp
            FROM page m LEFT JOIN intelligence.embedding e
              ON (e.channel_id,e.message_id)=(m.channel_id,m.message_id)
              AND e.attachment_id IS NULL AND e.profile=:profile
              AND m.channel_id=ANY(CAST(:indexed AS bigint[]))
              AND e.version=sha256(convert_to(m.content,'UTF8'))
            ORDER BY m.message_id DESC
        """),
            dict(
                catalog.params,
                all_ids=ids is None,
                selected=list(ids or ()),
                needle=contains or "",
                n=limit,
                indexed=channels,
                profile=profile,
                before=before or 2**63 - 1,
            ),
        )

        # pgvector binary header stores dimension and reserved word
        return [
            Point(
                record=catalog.decode(row=r).record,
                stamp=r["stamp"],
                vector=struct.unpack_from(">768f", r["vec"], 4)
                if r["vec"]
                else None,
            )
            for r in rows.mappings()
        ]
