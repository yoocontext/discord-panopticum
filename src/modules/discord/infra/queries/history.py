from datetime import datetime

from sqlalchemy import text

from modules.discord.application.contracts.history import (
    Channel,
    Cursor,
    Gap,
    State,
)
from modules.discord.application.contracts.sources import Source
from modules.discord.infra.queries.mappers import history as mapper
from modules.discord.infra.queries.messages import MessageQueries


class HistoryQueries(MessageQueries):
    async def cursors(self) -> tuple[Cursor, ...]:
        rows = await self.session.execute(
            text("""
            SELECT guild_id,s.* FROM discord.channel_sync s
            JOIN discord.channel USING(channel_id)
        """)
        )

        return tuple(mapper.cursor(row=r) for r in rows.mappings())

    async def lock(
        self,
        *,
        source: Source,
    ) -> Cursor | None:
        rows = await self.session.execute(
            text("""
            SELECT guild_id,s.* FROM discord.channel_sync s
            JOIN discord.channel USING(channel_id)
            WHERE channel_id=:c AND guild_id=:g FOR UPDATE OF s
        """),
            dict(
                c=source.channel_id,
                g=source.guild_id,
            ),
        )

        row = rows.mappings().one_or_none()

        return mapper.cursor(row=row) if row else None

    async def register(
        self,
        *,
        channel: Channel,
        since_id: int,
        at: datetime,
    ) -> None:
        params = dict(
            g=channel.source.guild_id,
            c=channel.source.channel_id,
            guild=channel.guild_name,
            name=channel.name,
            kind=channel.kind,
            parent=channel.parent_id,
            since=since_id,
            at=at,
        )

        await self.session.execute(
            text("""
            INSERT INTO discord.guild(guild_id,name,state) VALUES(:g,:guild,1)
            ON CONFLICT(guild_id) DO UPDATE SET name=excluded.name,state=1
            WHERE discord.guild.name IS DISTINCT FROM excluded.name
                OR discord.guild.state <> 1
        """),
            params,
        )

        await self.session.execute(
            text("""
            INSERT INTO discord.channel(channel_id,guild_id,name,kind,parent_id)
            VALUES(:c,:g,:name,:kind,:parent)
            ON CONFLICT(channel_id) DO UPDATE SET name=excluded.name,
                kind=excluded.kind,parent_id=excluded.parent_id
            WHERE (discord.channel.name,discord.channel.kind,
                   discord.channel.parent_id) IS DISTINCT FROM
                  (excluded.name,excluded.kind,excluded.parent_id)
        """),
            params,
        )

        await self.session.execute(
            text("""
            INSERT INTO discord.channel_sync AS s
                (channel_id,since_id,verified_at)
            VALUES(:c,:since,:at) ON CONFLICT(channel_id) DO UPDATE SET
            since_id=excluded.since_id,verified_at=:at,
            state=CASE WHEN s.state=3 OR s.since_id>:since THEN 0
                       ELSE s.state END,
            before_id=CASE WHEN s.state=3 OR s.since_id>:since THEN NULL
                           ELSE s.before_id END
        """),
            params,
        )

        await self.session.execute(
            text("""
            UPDATE discord.sync_gap SET until_at=:at
            WHERE channel_id=:c AND scope=1 AND until_at IS NULL
        """),
            params,
        )

        if channel.forum is not None:
            await self._forum(channel=channel)

    async def expire(
        self,
        *,
        source: Source,
        since_id: int,
    ) -> None:
        params = dict(
            c=source.channel_id,
            since=since_id,
        )

        await self.session.execute(
            text("""
            UPDATE discord.channel_sync SET since_id=:since
            WHERE channel_id=:c AND since_id<:since
        """),
            params,
        )

        for table in ("message", "message_change"):
            await self.session.execute(
                text(f"""
                DELETE FROM discord.{table}
                WHERE channel_id=:c AND message_id<:since
            """),
                params,
            )

        await self.session.execute(
            text("""
            DELETE FROM discord.sync_gap WHERE channel_id=:c AND scope=1
            AND until_at<to_timestamp(
                ((CAST(:since AS bigint) >> 22)+1420070400000)/1000.0)
        """),
            params,
        )

    async def _forum(
        self,
        *,
        channel: Channel,
    ) -> None:
        params = dict(
            c=channel.source.channel_id,
            g=channel.source.guild_id,
            p=channel.parent_id,
            name=channel.forum,
        )

        await self.session.execute(
            text("""
            INSERT INTO discord.channel(channel_id,guild_id,name,kind)
            VALUES(:p,:g,:name,15)
            ON CONFLICT(channel_id) DO UPDATE SET name=excluded.name
        """),
            params,
        )

        await self.session.execute(
            text("""
            DELETE FROM discord.thread_tag WHERE thread_id=:c
        """),
            params,
        )

        for tag, name in channel.tags:
            await self.session.execute(
                text("""
                INSERT INTO discord.forum_tag(tag_id,channel_id,name)
                VALUES(:tag,:p,:name)
                ON CONFLICT(tag_id) DO UPDATE SET name=excluded.name
            """),
                dict(
                    tag=tag,
                    p=channel.parent_id,
                    name=name,
                ),
            )

            await self.session.execute(
                text("""
                INSERT INTO discord.thread_tag VALUES(:c,:tag)
            """),
                dict(
                    c=channel.source.channel_id,
                    tag=tag,
                ),
            )

        await self.session.execute(
            text("""
            DELETE FROM discord.forum_tag f WHERE channel_id=:p
            AND NOT EXISTS(SELECT FROM discord.thread_tag t
                           WHERE t.tag_id=f.tag_id)
        """),
            params,
        )

    async def advance(
        self,
        *,
        source: Source,
        before_id: int | None,
        state: State,
        at: datetime,
        revisit: bool,
    ) -> None:
        await self.session.execute(
            text("""
            UPDATE discord.channel_sync SET before_id=:before,state=:state,
                checked_at=:at,next_attempt_at=NULL,failures=0,last_error=NULL,
                revisit=:revisit, pins_due=true
            WHERE channel_id=:c
        """),
            dict(
                c=source.channel_id,
                before=before_id,
                state=int(state),
                at=at,
                revisit=revisit,
            ),
        )

    async def failure(
        self,
        *,
        source: Source,
        reason: str,
        retry_at: datetime,
        blocked: bool,
        at: datetime,
    ) -> None:
        await self.session.execute(
            text("""
            UPDATE discord.channel_sync SET last_error=:reason,
                failures=failures+1,next_attempt_at=:retry,checked_at=:at,
                state=CASE WHEN :blocked THEN 3 ELSE state END
            WHERE channel_id=:c
        """),
            dict(
                c=source.channel_id,
                reason=reason,
                retry=retry_at,
                blocked=blocked,
                at=at,
            ),
        )

    async def disconnect(
        self,
        *,
        source: Source,
    ) -> None:
        params = dict(
            c=source.channel_id,
            g=source.guild_id,
        )

        await self.session.execute(
            text("""
            DELETE FROM discord.channel WHERE guild_id=:g AND channel_id=:c
        """),
            params,
        )

        await self.session.execute(
            text("""
            DELETE FROM discord.channel p WHERE guild_id=:g AND kind=15
            AND NOT EXISTS(SELECT FROM discord.channel t
                           WHERE t.parent_id=p.channel_id)
        """),
            params,
        )

        await self.session.execute(
            text("""
            DELETE FROM discord.guild WHERE guild_id=:g AND NOT EXISTS(
                SELECT FROM discord.channel WHERE guild_id=:g)
        """),
            params,
        )

    async def interrupt(
        self,
        *,
        source: Source,
        at: datetime,
        reason: int,
    ) -> None:
        params = dict(
            c=source.channel_id,
            g=source.guild_id,
            at=at,
            reason=reason,
        )

        await self.session.execute(
            text("""
            INSERT INTO discord.sync_gap
                (guild_id,channel_id,from_at,reason,scope)
            SELECT :g,channel_id,coalesce(verified_at,:at),:reason,1
            FROM discord.channel_sync WHERE channel_id=:c
            ON CONFLICT DO NOTHING
        """),
            params,
        )

        await self.session.execute(
            text("""
            UPDATE discord.channel_sync SET
                revisit=state=1,state=CASE WHEN state=2 THEN 0 ELSE state END,
                before_id=CASE WHEN state=2 THEN NULL ELSE before_id END
            WHERE channel_id=:c
        """),
            params,
        )

    async def gaps(
        self,
        *,
        channels: list[int],
    ) -> tuple[Gap, ...]:
        rows = await self.session.execute(
            text("""
            SELECT * FROM discord.sync_gap WHERE scope=1
            AND channel_id=ANY(CAST(:ids AS bigint[])) ORDER BY gap_id
        """),
            dict(ids=channels),
        )

        return tuple(mapper.gap(row=r) for r in rows.mappings())

    async def pins(
        self,
        *,
        source: Source,
        values: dict[int, datetime | None] | None,
    ) -> None:
        channel = source.channel_id

        await self.session.execute(
            text("""
            UPDATE discord.channel_sync SET pins_due=:due WHERE channel_id=:c
        """),
            dict(
                c=channel,
                due=values is None,
            ),
        )

        if values is None:
            return

        await self.session.execute(
            text("""
            DELETE FROM discord.message_pin WHERE channel_id=:c
        """),
            dict(c=channel),
        )

        if values:
            await self.session.execute(
                text("""
                INSERT INTO discord.message_pin(channel_id,message_id,pinned_at)
                SELECT channel_id,message_id,:at FROM discord.message
                WHERE channel_id=:c AND message_id=:id
            """),
                [
                    dict(
                        c=channel,
                        id=i,
                        at=at,
                    )
                    for i, at in values.items()
                ],
            )

        await self.session.execute(
            text("""
            UPDATE discord.channel_sync SET next_attempt_at=NULL,
                last_error=NULL,failures=0 WHERE channel_id=:c
        """),
            dict(c=channel),
        )
