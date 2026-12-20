from dataclasses import dataclass
from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from modules.intelligence.application.services.turns import Line
from modules.intelligence.infra.queries.mappers import turns as mapper


@dataclass(kw_only=True)
class Turns:
    session: AsyncSession

    async def next_day(
        self,
        *,
        build: int,
    ) -> tuple[int, date] | None:
        row = (
            await self.session.execute(
                text("""
            SELECT channel_id,day FROM intelligence.analytics_day
            WHERE build=:build AND pending AND built_at IS NOT NULL
            ORDER BY day,channel_id LIMIT 1 FOR UPDATE
        """),
                dict(build=build),
            )
        ).first()

        return (row[0], row[1]) if row else None

    async def lines(
        self,
        *,
        build: int,
        channel: int,
        day: date,
    ) -> list[Line]:
        rows = await self.session.execute(
            text("""
            WITH source AS (
                SELECT m.message_id,m.author_id,m.reply_to_id,
                    CASE WHEN m.content ~ '[^[:space:]]' THEN m.content END
                        content,
                    t.turn_id,t.discussion,t.reason,t.parent,b.guild_id,
                    f.embedding::real[] AS embedding,
                    timestamptz '2015-01-01 UTC'+
                        (m.message_id>>22)*interval '1 millisecond' stamp
                FROM discord.message m JOIN intelligence.analytics_build b ON
                    b.id=:build
                LEFT JOIN intelligence.text_fact f
                    ON (f.channel_id,f.message_id)=(m.channel_id,m.message_id)
                    AND f.profile=b.profile
                LEFT JOIN intelligence.turn_line t ON t.build=b.id
                    AND t.channel_id=m.channel_id AND t.message_id=m.message_id
                    AND t.day<:day
                WHERE m.channel_id=:channel
                    AND m.message_id>=intelligence.day_id(CAST(:day AS date)-1)
                    AND m.message_id<intelligence.day_id(CAST(:day AS date)+1)
                    AND (m.message_id>=intelligence.day_id(:day) OR t.turn_id
                        IS NOT NULL)
            )
            SELECT s.*, (SELECT count(*) + count(*) FILTER(WHERE
                g.until_at<=s.stamp)
                FROM discord.sync_gap g WHERE g.guild_id=s.guild_id AND
                    g.scope=1
                AND (g.channel_id IS NULL OR g.channel_id=:channel)
                AND g.from_at<=s.stamp) segment
            FROM source s ORDER BY message_id
        """),
            dict(
                build=build,
                channel=channel,
                day=day,
            ),
        )

        return [mapper.line(row=row) for row in rows.mappings()]

    async def save(
        self,
        *,
        build: int,
        channel: int,
        day: date,
        lines: list[Line],
    ) -> None:
        params = dict(
            build=build,
            channel=channel,
            day=day,
        )
        old = await self.session.execute(
            text("""
            SELECT message_id,turn_id,discussion FROM intelligence.turn_line
            WHERE build=:build AND channel_id=:channel AND day=:day
            ORDER BY message_id
        """),
            params,
        )
        changed = old.all() != [
            (line.id, line.turn, line.discussion) for line in lines
        ]

        await self.session.execute(
            text("""
            DELETE FROM intelligence.turn_line
            WHERE build=:build AND channel_id=:channel AND day=:day
        """),
            params,
        )

        if lines:
            await self.session.execute(
                text("""
                INSERT INTO intelligence.turn_line(build,channel_id,day,
                    message_id,turn_id,discussion,parent,reason)
                VALUES (:build,:channel,:day,:id,:turn,:discussion,:parent,
                    :reason)
            """),
                [
                    dict(
                        **params,
                        id=line.id,
                        turn=line.turn,
                        discussion=line.discussion,
                        parent=line.parent,
                        reason=line.reason,
                    )
                    for line in lines
                ],
            )

        await self.session.execute(
            text("""
            UPDATE intelligence.analytics_day d SET pending=(day<>:day)
            WHERE build=:build AND channel_id=:channel
                AND (day=:day OR (day=CAST(:day AS date)+1 AND EXISTS (
                    SELECT FROM intelligence.turn_line t
                    WHERE t.build=d.build AND t.channel_id=d.channel_id AND
                        t.day=d.day
                    AND :changed)))
        """),
            dict(
                **params,
                changed=changed,
            ),
        )
