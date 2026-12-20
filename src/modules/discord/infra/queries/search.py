from dataclasses import dataclass
from typing import Any

from sqlalchemy import text

from modules.discord.application.contracts.catalog import Catalog
from modules.discord.application.contracts.search import (
    Filters,
    LexicalMode,
    Match,
)
from modules.discord.application.contracts.sources import (
    DirectoryEntry,
    Source,
)
from modules.discord.infra.queries.bounds import bounds
from modules.discord.infra.queries.mappers import search as mapper
from modules.discord.infra.queries.surroundings import (
    WindowQueries,
    details,
)


def _predicate(
    *,
    filters: Filters,
) -> str:
    clauses = [
        "m.content IS NOT NULL",
        "m.message_id>=:lo AND m.message_id<:hi",
    ]

    if filters.channel_ids is not None:
        clauses.append("""(c.channel_id=ANY(CAST(:channels AS bigint[]))
            OR (c.kind IN (10,11,12)
                AND c.parent_id=ANY(CAST(:channels AS bigint[]))))""")

    if filters.thread_ids is not None:
        clauses.append("c.kind IN (10,11,12)")

    if filters.author_id is not None:
        clauses.append("m.author_id=:author")

    if filters.tag_id is not None:
        clauses.append("""EXISTS (SELECT FROM discord.thread_tag t
            WHERE t.thread_id=m.channel_id AND t.tag_id=:tag)""")

    if filters.pinned is not None:
        clauses.append("""EXISTS (SELECT FROM discord.message_pin p
            WHERE (p.channel_id,p.message_id)=(m.channel_id,m.message_id))
            =:pinned""")

    if filters.has_replies is not None:
        clauses.append("""EXISTS (SELECT FROM discord.message r
            WHERE r.channel_id=m.channel_id AND r.reply_to_id=m.message_id
            AND r.content IS NOT NULL AND r.message_id>=:lo
            AND r.message_id<:hi)=:replies""")

    if filters.has_files is not None:
        clauses.append("""EXISTS (SELECT FROM discord.attachment a
            WHERE (a.channel_id,a.message_id)=(m.channel_id,m.message_id))
            =:files""")

    if filters.filename is not None or filters.file_kind is not None:
        clauses.append(f"""EXISTS (SELECT FROM discord.attachment a
            WHERE (a.channel_id,a.message_id)=(m.channel_id,m.message_id)
            AND {_file_filter(filters=filters)})""")

    return " AND ".join(clauses)


def _file_filter(
    *,
    filters: Filters,
) -> str:
    clauses = ["true"]

    if filters.filename is not None:
        clauses.append("strpos(a.filename,:filename)>0")

    if filters.file_kind is not None:
        clauses.append("a.kind=:kind")

    return " AND ".join(clauses)


def _part(
    *,
    field: str,
    mode: LexicalMode,
) -> tuple[str, str]:
    if mode == LexicalMode.EXACT:
        return f"strpos({field},:query)>0", "1::real"

    words = f"to_tsvector('russian',{field})"
    query = "plainto_tsquery('russian',:query)"

    return f"{words} @@ {query}", f"ts_rank_cd({words},{query})"


@dataclass(kw_only=True)
class SearchQueries(WindowQueries):
    async def find(
        self,
        *,
        sources: frozenset[Source],
        since_id: int,
        filters: Filters,
        mode: LexicalMode,
        query: str,
        limit: int,
    ) -> tuple[Match, ...]:
        lo, hi = bounds(
            period=filters.period,
            since_id=since_id,
        )
        content, score = _part(
            field="m.content",
            mode=mode,
        )
        filename, file_score = _part(
            field="a.filename",
            mode=mode,
        )
        params = self._params(
            sources=sources,
            lo=lo,
            hi=hi,
            filters=filters,
        )
        params.update(
            query=query,
            n=limit,
        )

        rows = await self.session.execute(
            text(f"""
            WITH eligible AS NOT MATERIALIZED (
                SELECT m.channel_id,m.message_id,m.content
                FROM unnest(CAST(:guilds AS bigint[]),CAST(:ids AS bigint[]))
                    AS allowed(guild_id,channel_id)
                JOIN discord.channel c USING(guild_id,channel_id)
                JOIN discord.message m USING(channel_id)
                WHERE {_predicate(filters=filters)}
            ), parts AS (
                SELECT m.channel_id,m.message_id,NULL::bigint attachment_id,
                    {score} score FROM eligible m WHERE {content}
                UNION ALL
                SELECT m.channel_id,m.message_id,a.attachment_id,
                    {file_score} score FROM eligible m
                JOIN discord.attachment a USING(channel_id,message_id)
                WHERE a.message_id>=:lo AND a.message_id<:hi
                    AND {filename} AND {_file_filter(filters=filters)}
            ), best AS (
                SELECT channel_id,message_id,max(score) score,
                    bool_or(attachment_id IS NULL) text_match,
                    array_agg(attachment_id ORDER BY attachment_id)
                        FILTER(WHERE attachment_id IS NOT NULL) file_ids
                FROM parts GROUP BY channel_id,message_id
                ORDER BY score DESC,message_id DESC,channel_id LIMIT :n
            )
            SELECT c.guild_id,m.*,b.score,b.text_match,b.file_ids,{details}
            FROM best b JOIN discord.message m USING(channel_id,message_id)
            JOIN discord.channel c USING(channel_id)
            ORDER BY b.score DESC,m.message_id DESC,m.channel_id
        """),
            params,
        )

        return tuple(mapper.match(row=r) for r in rows.mappings())

    def _params(
        self,
        *,
        sources: frozenset[Source],
        lo: int,
        hi: int,
        filters: Filters,
    ) -> dict[str, Any]:
        params: dict[str, Any] = dict(
            guilds=[s.guild_id for s in sources],
            ids=[s.channel_id for s in sources],
            lo=lo,
            hi=hi,
            channels=list(filters.channel_ids or ()),
            author=filters.author_id,
            tag=filters.tag_id,
            pinned=filters.pinned,
            replies=filters.has_replies,
            files=filters.has_files,
            filename=filters.filename,
            kind=filters.file_kind,
        )

        return params

    async def directory(
        self,
        *,
        sources: frozenset[Source],
    ) -> tuple[DirectoryEntry, ...]:
        rows = await self.session.execute(
            text("""
            SELECT c.guild_id,c.channel_id,g.name guild,c.name,c.kind,
                s.since_id,s.state=2 AND NOT s.revisit
                AND s.verified_at IS NOT NULL AS complete
            FROM discord.channel c JOIN discord.guild g USING(guild_id)
            LEFT JOIN discord.channel_sync s USING(channel_id)
            WHERE c.channel_id=ANY(CAST(:scope AS bigint[]))
            ORDER BY c.guild_id,c.channel_id
        """),
            dict(scope=[s.channel_id for s in sources]),
        )

        return tuple(
            DirectoryEntry(
                source=Source(
                    guild_id=r.guild_id,
                    channel_id=r.channel_id,
                ),
                guild=r.guild,
                channel=r.name,
                kind=r.kind,
                since_id=r.since_id,
                complete=bool(r.complete),
            )
            for r in rows
        )

    def catalog(
        self,
        *,
        sources: frozenset[Source],
        since_id: int,
        filters: Filters,
    ) -> Catalog:
        lo, hi = bounds(
            period=filters.period,
            since_id=since_id,
        )
        messages = f"""
            SELECT c.guild_id,m.*,{details}
            FROM unnest(CAST(:guilds AS bigint[]),CAST(:ids AS bigint[]))
                AS allowed(guild_id,channel_id)
            JOIN discord.channel c USING(guild_id,channel_id)
            JOIN discord.message m USING(channel_id)
            WHERE {_predicate(filters=filters)}
        """
        parts = f"""
            SELECT NULL::bigint attachment_id, 0 kind, 0::bigint size,
                sha256(convert_to(m.content,'UTF8')) version
            UNION ALL
            SELECT a.attachment_id,a.kind,a.size,
                sha256(convert_to(jsonb_build_array(
                    a.kind,a.size,a.filename)::text,'UTF8'))
            FROM discord.attachment a
            WHERE (a.channel_id,a.message_id)=(m.channel_id,m.message_id)
                AND {_file_filter(filters=filters)}
        """

        return Catalog(
            messages=messages,
            parts=parts,
            params=self._params(
                sources=sources,
                lo=lo,
                hi=hi,
                filters=filters,
            ),
            decode=mapper.match,
        )
