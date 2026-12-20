from dataclasses import dataclass
from datetime import (
    UTC,
    datetime,
    timedelta,
)
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from modules.discord.application.contracts.statistics import Period
from modules.discord.application.interfaces.queries.statistics import Sample
from modules.discord.infra.queries.mappers import statistics as mapper


def _boundary(
    *,
    at: datetime,
) -> int:
    delta = at - datetime(2015, 1, 1, tzinfo=UTC)
    millis = -(-delta // timedelta(milliseconds=1))

    return min(2**63 - 1, max(0, millis << 22))


@dataclass(kw_only=True)
class StatisticsQueries:
    session: AsyncSession

    async def sample(
        self,
        *,
        guild_id: int,
        ids: frozenset[int],
        period: Period,
        cutoff: datetime,
        named: bool,
    ) -> Sample:
        start = max(period.start, cutoff)

        params: dict[str, Any] = dict(
            g=guild_id,
            ids=list(ids),
            start=start,
            end=period.end,
            left_id=_boundary(at=start),
            right_id=_boundary(at=period.end),
            zone=period.timezone,
            named=named,
        )

        activity = await self.session.execute(
            text("""
            SELECT channel_id,
                DATE(to_timestamp(((message_id >> 22)+1420070400000)/1000.0)
                    AT TIME ZONE :zone) AS day,
                count(*) FILTER(WHERE NOT attachment) messages,
                count(*) FILTER(WHERE attachment) files
            FROM (
                SELECT channel_id,message_id,false AS attachment
                FROM discord.message
                WHERE channel_id=ANY(CAST(:ids AS bigint[]))
                  AND message_id>=:left_id AND message_id<:right_id
                UNION ALL
                SELECT channel_id,message_id,true
                FROM discord.attachment
                WHERE channel_id=ANY(CAST(:ids AS bigint[]))
                  AND message_id>=:left_id AND message_id<:right_id
            ) items GROUP BY channel_id,day ORDER BY day,channel_id
        """),
            params,
        )

        population = (
            (
                await self.session.execute(
                    text("""
            SELECT * FROM discord.member_count WHERE guild_id=:g
            AND measured_at>=:start
            AND measured_at<:end ORDER BY day DESC LIMIT 1
        """),
                    params,
                )
            )
            .mappings()
            .first()
        )

        incomplete = await self.session.scalar(
            text("""
            SELECT count(*)<>cardinality(CAST(:ids AS bigint[])) OR
                bool_or(s.state<>2 OR s.since_id>:left_id
                    OR s.verified_at IS NULL
                    OR :end>now() OR EXISTS(
                        SELECT FROM discord.sync_gap x
                        WHERE x.channel_id=s.channel_id
                        AND x.scope=1
                        AND x.from_at<:end
                        AND (x.until_at IS NULL OR x.until_at>:start)))
            FROM discord.channel_sync s
            WHERE s.channel_id=ANY(CAST(:ids AS bigint[]))
        """),
            params,
        )

        rows = (
            (
                await self.session.execute(
                    text("""
            WITH channels AS (
                SELECT c.channel_id,g.voice_verified_at AS verified
                FROM discord.channel c JOIN discord.guild g USING(guild_id)
                WHERE c.guild_id=:g AND c.channel_id=ANY(CAST(:ids AS bigint[]))
                AND c.kind IN (2,13)
            ), segments AS (
                SELECT channel_id,observed_from,observed_until,true AS win,
                       named::int AS n,NULL::bigint AS uid,NULL::text AS label
                FROM discord.voice_window JOIN channels USING(channel_id)
                UNION ALL
                SELECT channel_id, observed_from, observed_until, false, total,
                    NULL, NULL
                FROM discord.voice_occupancy JOIN channels USING(channel_id)
                UNION ALL
                SELECT i.channel_id,observed_from,observed_until,false,1,
                       CASE WHEN :named THEN i.user_id END,
                       coalesce(m.nick,m.global_name,m.username)
                FROM discord.voice_interval i JOIN channels USING(channel_id)
                LEFT JOIN discord.member m ON :named
                AND m.guild_id=:g
                AND m.user_id=i.user_id
            )
            SELECT win,n,uid,label,verified,observed_until IS NULL AS live,
                greatest(observed_from,:start) lo,
                least(coalesce(observed_until,verified),:end) hi,
                (SELECT count(*) FROM channels) expected
            FROM segments JOIN channels USING(channel_id)
            WHERE observed_until IS NULL OR (observed_until>:start AND
                observed_from<:end)
        """),
                    params,
                )
            )
            .mappings()
            .all()
        )

        live = [r for r in rows if r.live]
        data = [r for r in rows if r.hi > r.lo]
        current = (
            sum(r.n for r in live if not r.win)
            if any(r.win for r in live)
            else None
        )

        return Sample(
            activity=tuple(mapper.activity(row=r) for r in activity.mappings()),
            population=mapper.population(row=population)
            if population
            else None,
            incomplete=bool(incomplete),
            channels=rows[0].expected if rows else 0,
            current=current,
            verified_at=rows[0].verified if rows else None,
            windows=tuple(mapper.span(row=r) for r in data if r.win),
            spans=tuple(mapper.span(row=r) for r in data if not r.win),
        )
