import json
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from modules.intelligence.application.contracts.embedding import (
    Catalog,
    Encoded,
    Page,
    Profile,
    Ranking,
    Vector,
)
from modules.intelligence.infra.queries.mappers import embeddings as mapper

_profile = """
    CASE WHEN p.attachment_id IS NULL THEN CAST(:text_key AS text)
         WHEN p.kind=3 THEN CAST(:video_key AS text)
         ELSE CAST(:image_key AS text) END
"""


@dataclass(kw_only=True)
class Embeddings:
    session: AsyncSession

    async def position(self) -> tuple[int, int]:
        result = await self.session.execute(
            text("SELECT channel_id,message_id FROM intelligence.scan")
        )
        row = result.first()

        return (row[0], row[1]) if row else (0, 0)

    async def page(
        self,
        *,
        catalog: Catalog,
        profile: Profile,
        cursor: tuple[int, int],
        ids: frozenset[int],
    ) -> Page:
        condition = (
            "channel_id=:channel AND message_id=ANY(CAST(:pick AS bigint[]))"
            if ids
            else "(channel_id,message_id)>(:channel,:message)"
        )

        rows = await self.session.execute(
            text(f"""
            WITH messages AS NOT MATERIALIZED ({catalog.messages}),
            batch AS MATERIALIZED (
                SELECT guild_id,channel_id,message_id,content FROM messages
                WHERE {condition}
                ORDER BY channel_id,message_id LIMIT :batch
            )
            SELECT m.*,p.*,
                CASE WHEN p.attachment_id IS NULL
                    AND m.content !~ '[^[:space:]]'
                    THEN e.version IS NOT NULL
                    ELSE e.version IS DISTINCT FROM p.version
                        OR e.profile<>{_profile} END AS stale
            FROM batch m CROSS JOIN LATERAL ({catalog.parts}) p
            LEFT JOIN intelligence.embedding e
              ON (e.channel_id,e.message_id)=(m.channel_id,m.message_id)
              AND e.attachment_id IS NOT DISTINCT FROM p.attachment_id
            ORDER BY m.channel_id,m.message_id,p.attachment_id
        """),
            dict(
                catalog.params,
                channel=cursor[0],
                pick=list(ids),
                message=cursor[1],
                batch=profile.page_size,
                text_key=profile.text_key,
                image_key=profile.image_key,
                video_key=profile.video_key,
            ),
        )

        return mapper.page(rows=list(rows.mappings()))

    async def advance(
        self,
        *,
        cursor: tuple[int, int] | None,
    ) -> None:
        channel, message = cursor or (0, 0)
        await self.session.execute(
            text("""
            INSERT INTO intelligence.scan(channel_id,message_id)
            VALUES(:channel,:message)
            ON CONFLICT(singleton) DO UPDATE SET
                channel_id=excluded.channel_id,message_id=excluded.message_id
        """),
            dict(
                channel=channel,
                message=message,
            ),
        )

    async def save(
        self,
        *,
        catalog: Catalog,
        profile: Profile,
        values: list[Encoded],
    ) -> int:
        batch = [
            dict(
                c=v.part.source.channel_id,
                m=v.part.message_id,
                a=v.part.attachment_id,
                version=v.part.version.hex(),
                failure=v.failure,
                vec=str(list(v.vector)) if v.vector else None,
            )
            for v in values
        ]

        saved = await self.session.scalars(
            text(f"""
            WITH messages AS NOT MATERIALIZED ({catalog.messages}),
            batch AS (SELECT * FROM jsonb_to_recordset(CAST(:data AS jsonb))
                AS b(c bigint,m bigint,a bigint,version text,
                     failure text,vec text)),
            cleared AS (
                DELETE FROM intelligence.embedding e
                USING batch b, messages m
                WHERE b.failure='empty' AND e.attachment_id IS NULL
                    AND (e.channel_id,e.message_id)=(b.c,b.m)
                    AND (m.channel_id,m.message_id)=(b.c,b.m)
                    AND m.content !~ '[^[:space:]]'
            )
            INSERT INTO intelligence.embedding
                (channel_id,message_id,attachment_id,profile,version,
                 failure,embedding)
            SELECT b.c,b.m,b.a,{_profile},p.version,b.failure,
                CAST(b.vec AS vector)
            FROM batch b JOIN messages m
                ON (b.c,b.m)=(m.channel_id,m.message_id)
            CROSS JOIN LATERAL ({catalog.parts}) p
            WHERE b.failure IS DISTINCT FROM 'empty'
                AND p.attachment_id IS NOT DISTINCT FROM b.a
                AND p.version=decode(b.version,'hex')
            ON CONFLICT(channel_id,message_id,attachment_id) DO UPDATE SET
                profile=excluded.profile,version=excluded.version,
                failure=excluded.failure,embedding=excluded.embedding
            RETURNING 1
        """),
            dict(
                catalog.params,
                data=json.dumps(batch),
                text_key=profile.text_key,
                image_key=profile.image_key,
                video_key=profile.video_key,
            ),
        )

        return len(saved.all())

    async def rank(
        self,
        *,
        catalog: Catalog,
        profile: Profile,
        vector: Vector,
        limit: int,
        kinds: frozenset[int],
    ) -> Ranking:
        rows = await self.session.execute(
            text(f"""
            WITH messages AS NOT MATERIALIZED ({catalog.messages}),
            scores AS MATERIALIZED (
                SELECT m.channel_id,m.message_id,p.attachment_id,
                    (p.attachment_id IS NOT NULL AND p.kind NOT IN (1,3))
                        AS unsupported,
                    1-(e.embedding <=> CAST(:vector AS vector)) score
                FROM messages m CROSS JOIN LATERAL ({catalog.parts}) p
                LEFT JOIN intelligence.embedding e
                  ON (e.channel_id,e.message_id)=(m.channel_id,m.message_id)
                  AND e.attachment_id IS NOT DISTINCT FROM p.attachment_id
                  AND e.profile={_profile} AND e.version=p.version
                WHERE (p.attachment_id IS NULL AND m.content ~ '[^[:space:]]'
                        AND 0=ANY(CAST(:kinds AS int[])))
                    OR (p.attachment_id IS NOT NULL AND p.kind IN (1,3)
                        AND p.kind=ANY(CAST(:kinds AS int[])))
                    OR (p.attachment_id IS NOT NULL AND p.kind NOT IN (1,3)
                        AND :all_types)
            ), best AS (
                SELECT channel_id,message_id,max(score) score,
                    bool_or(attachment_id IS NULL) text_match,
                    array_agg(attachment_id ORDER BY score DESC,attachment_id)
                        FILTER(WHERE attachment_id IS NOT NULL) file_ids,
                    (array_agg(attachment_id ORDER BY score DESC,
                        attachment_id NULLS FIRST))[1] best_file
                FROM scores WHERE score IS NOT NULL
                GROUP BY channel_id,message_id
                ORDER BY score DESC,message_id DESC,channel_id LIMIT :n
            ), coverage AS (
                SELECT count(*) FILTER(WHERE NOT unsupported) missing,
                    count(*) FILTER(WHERE unsupported) unsupported
                FROM scores WHERE score IS NULL
            )
            SELECT m.*,b.score,b.text_match,b.file_ids,b.best_file,c.*
            FROM coverage c LEFT JOIN best b ON true
            LEFT JOIN messages m USING(channel_id,message_id)
            ORDER BY b.score DESC,b.message_id DESC,b.channel_id
        """),
            dict(
                catalog.params,
                vector=str(list(vector)),
                text_key=profile.text_key,
                image_key=profile.image_key,
                video_key=profile.video_key,
                kinds=list(kinds),
                all_types=kinds == frozenset({0, 1, 3}),
                n=limit,
            ),
        )

        results = rows.mappings().all()

        return Ranking(
            matches=tuple(
                catalog.decode(row=r) for r in results if r["score"] is not None
            ),
            missing=results[0]["missing"],
            unsupported=results[0]["unsupported"],
        )
