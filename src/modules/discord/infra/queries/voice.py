from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.contracts.voice import (
    Frame,
    Room,
)


@dataclass(kw_only=True)
class VoiceQueries:
    session: AsyncSession

    async def registered(
        self,
        *,
        guild_id: int,
    ) -> frozenset[int]:
        ids = await self.session.scalars(
            text("""
            SELECT channel_id FROM discord.channel
            JOIN discord.channel_sync USING(channel_id)
            WHERE guild_id=:g AND kind IN (2,13)
        """),
            dict(g=guild_id),
        )

        return frozenset(ids)

    async def record(
        self,
        *,
        frame: Frame,
        rooms: tuple[Room, ...],
        cutoff: datetime,
    ) -> None:
        row = (
            await self.session.execute(
                text("""
            SELECT voice_verified_at FROM discord.guild
            WHERE guild_id=:g FOR UPDATE
        """),
                dict(g=frame.guild_id),
            )
        ).first()

        if row is None or (row[0] and row[0] >= frame.at):
            return

        params: dict[str, Any] = dict(
            g=frame.guild_id,
            at=frame.at,
            previous=row[0] or frame.at,
            ids=[r.channel.source.channel_id for r in rooms],
            afk=[r.channel.source.channel_id for r in frame.rooms if r.afk],
            named=frame.named,
            restart=frame.restart,
            cutoff=cutoff,
        )

        await self._coverage(params=params)

        if frame.named:
            await self._participants(
                frame=frame,
                rooms=rooms,
                params=params,
            )

        elif rooms:
            await self._counts(
                rooms=rooms,
                params=params,
            )

        if frame.member_count is not None:
            await self.session.execute(
                text("""
                INSERT INTO discord.member_count VALUES
                (:g,DATE(:at AT TIME ZONE 'UTC'),:at,:total,:approx)
                ON CONFLICT(guild_id,day) DO UPDATE SET
                measured_at=:at,total=:total,approximate=:approx
            """),
                dict(
                    params,
                    total=frame.member_count,
                    approx=frame.approximate,
                ),
            )

        await self.session.execute(
            text("""
            UPDATE discord.guild SET voice_verified_at=:at WHERE guild_id=:g
        """),
            params,
        )

        if frame.restart or frame.maintenance:
            await self._expire(params=params)

    async def _coverage(
        self,
        *,
        params: dict[str, Any],
    ) -> None:
        await self.session.execute(
            text("""
            WITH closed AS (
                UPDATE discord.voice_window w SET observed_until=
                    CASE WHEN :restart OR NOT (
                        w.channel_id=ANY(CAST(:ids AS bigint[]))
                        OR w.channel_id=ANY(CAST(:afk AS bigint[]))
                    ) THEN CAST(:previous AS timestamptz)
                    ELSE CAST(:at AS timestamptz) END
                FROM discord.channel c
                WHERE c.guild_id=:g AND w.channel_id=c.channel_id
                AND w.observed_until IS NULL AND (
                    :restart OR w.named<>:named
                    OR NOT (w.channel_id=ANY(CAST(:ids AS bigint[])))
                )
                RETURNING w.channel_id,w.observed_until
            ), intervals AS (
                UPDATE discord.voice_interval i SET
                    observed_until=x.observed_until
                FROM closed x
                WHERE i.channel_id=x.channel_id AND i.observed_until IS NULL
            ), counts AS (
                UPDATE discord.voice_occupancy o SET
                    observed_until=x.observed_until
                FROM closed x
                WHERE o.channel_id=x.channel_id AND o.observed_until IS NULL
            )
            INSERT INTO discord.sync_gap(guild_id, channel_id, from_at, reason,
                scope)
            SELECT :g,channel_id,observed_until,1,2 FROM closed
            WHERE observed_until<:at
        """),
            params,
        )

        if not params["ids"]:
            return

        await self.session.execute(
            text("""
            WITH opened AS (
                INSERT INTO discord.voice_window(channel_id,observed_from,named)
                SELECT unnest(CAST(:ids AS bigint[])),:at,:named
                ON CONFLICT DO NOTHING RETURNING channel_id
            ), started AS (
                UPDATE discord.channel c SET voice_observed_from=:at
                FROM opened x
                WHERE x.channel_id=c.channel_id
                AND c.voice_observed_from IS NULL
            )
            UPDATE discord.sync_gap SET until_at=:at
            WHERE scope=2 AND until_at IS NULL
            AND channel_id IN (SELECT channel_id FROM opened)
        """),
            params,
        )

    async def _counts(
        self,
        *,
        rooms: tuple[Room, ...],
        params: dict[str, Any],
    ) -> None:
        values = dict(params, totals=[r.total for r in rooms])

        await self.session.execute(
            text("""
            UPDATE discord.voice_occupancy o SET observed_until=:at
            FROM unnest(CAST(:ids AS bigint[]),CAST(:totals AS int[])) s(id,n)
            WHERE o.channel_id=id AND o.observed_until IS NULL AND o.total<>n
        """),
            values,
        )

        await self.session.execute(
            text("""
            INSERT INTO discord.voice_occupancy(channel_id,observed_from,total)
            SELECT id,:at,n
            FROM unnest(CAST(:ids AS bigint[]),CAST(:totals AS int[])) s(id,n)
            ON CONFLICT DO NOTHING
        """),
            values,
        )

    async def _participants(
        self,
        *,
        frame: Frame,
        rooms: tuple[Room, ...],
        params: dict[str, Any],
    ) -> None:
        present = [
            (r.channel.source.channel_id, p)
            for r in rooms
            for p in r.people
            if not p.bot
        ]
        people = {p.user_id: p for _, p in present}

        if len(people) != len(present):
            raise ValueError("Multiple rooms for one participant")

        people.update({p.user_id: p for p in frame.updates if not p.bot})

        for member in people.values():
            await self.session.execute(
                text("""
                WITH old AS MATERIALIZED (
                    SELECT nick FROM discord.member
                    WHERE guild_id=:g AND user_id=:u
                ), saved AS (
                    INSERT INTO discord.member VALUES
                        (:g,:u,:nick,:global_name,:username)
                    ON CONFLICT(guild_id,user_id) DO UPDATE SET nick=:nick,
                    global_name=:global_name,username=:username
                )
                INSERT INTO discord.guild_change
                SELECT :g,:u,:at,(SELECT nick FROM old),:nick
                WHERE NOT EXISTS(SELECT FROM old)
                    OR (SELECT nick FROM old) IS DISTINCT FROM :nick
            """),
                dict(
                    params,
                    u=member.user_id,
                    nick=member.nick,
                    global_name=member.global_name,
                    username=member.username,
                ),
            )

        await self.session.execute(
            text("""
            WITH sample AS (
                SELECT * FROM unnest(
                    CAST(:channels AS bigint[]), CAST(:users AS bigint[])
                ) AS s(c,u)
            ), departed AS (
                UPDATE discord.voice_interval i SET observed_until=:at
                WHERE i.channel_id=ANY(CAST(:ids AS bigint[])) AND
                    i.observed_until IS NULL
                AND NOT EXISTS(SELECT FROM sample
                WHERE c=i.channel_id AND u=i.user_id)
            )
            INSERT INTO discord.voice_interval(channel_id,user_id,observed_from)
            SELECT c,u,:at FROM sample ON CONFLICT DO NOTHING
        """),
            dict(
                params,
                channels=[c for c, _ in present],
                users=[p.user_id for _, p in present],
            ),
        )

    async def _expire(
        self,
        *,
        params: dict[str, Any],
    ) -> None:
        for table in ("voice_interval", "voice_occupancy", "voice_window"):
            await self.session.execute(
                text(f"""
                DELETE FROM discord.{table} v USING discord.channel c
                WHERE c.guild_id=:g AND c.channel_id=v.channel_id AND
                    v.observed_until<=:cutoff
            """),
                params,
            )

            await self.session.execute(
                text(f"""
                UPDATE discord.{table} v SET observed_from=:cutoff FROM
                    discord.channel c
                WHERE c.guild_id=:g AND c.channel_id=v.channel_id AND
                    v.observed_from<:cutoff
            """),
                params,
            )

        await self.session.execute(
            text("""
            DELETE FROM discord.guild_change
            WHERE guild_id=:g AND observed_at<:cutoff
        """),
            params,
        )

        await self.session.execute(
            text("""
            DELETE FROM discord.member m WHERE m.guild_id=:g AND NOT EXISTS(
                SELECT FROM discord.voice_interval i JOIN discord.channel c
                    USING(channel_id)
                WHERE c.guild_id=:g AND i.user_id=m.user_id)
        """),
            params,
        )

        await self.session.execute(
            text("""
            DELETE FROM discord.sync_gap
            WHERE guild_id=:g AND scope=2 AND until_at<=:cutoff
        """),
            params,
        )

        await self.session.execute(
            text("""
            DELETE FROM discord.member_count
            WHERE guild_id=:g AND measured_at<:cutoff
        """),
            params,
        )
