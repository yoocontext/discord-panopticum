from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from modules.intelligence.application.contracts.analytics import TopicEvidence
from modules.intelligence.application.contracts.evolution import TopicMonth
from modules.intelligence.infra.queries import direction_history as history
from modules.intelligence.infra.queries.directions import evidence
from modules.intelligence.infra.queries.lineage import alerts, links
from modules.intelligence.infra.queries.mappers import months as mapper

# Use the month of the first message even for a turn across midnight.
publish_month = """
    WITH turns AS MATERIALIZED (
        SELECT d.topic,t.turn_id,
            date '2015-01-01'+((t.turn_id>>22)/86400000)::int AS day,
            l2_normalize(sum(f.embedding)) point
        FROM intelligence.turn_line t
        JOIN intelligence.analytics_build b ON b.id=t.build
        JOIN intelligence.discussion d ON d.build=t.build AND d.id=t.discussion
        LEFT JOIN intelligence.text_fact f
            ON f.channel_id=t.channel_id AND f.message_id=t.message_id
            AND f.profile=b.profile
        WHERE t.build=:build AND t.turn_id>=intelligence.day_id(:month)
            AND t.turn_id<intelligence.day_id((CAST(:month AS date)+
                interval '1 month')::date)
        GROUP BY d.topic,t.turn_id
    ), points AS MATERIALIZED (
        SELECT * FROM turns WHERE point IS NOT NULL AND vector_norm(point)>0
    ), centers AS (
        SELECT topic,count(*) turns,count(DISTINCT day) days,
            l2_normalize(sum(point)) center
        FROM turns WHERE topic IS NOT NULL GROUP BY topic
    ), samples AS (
        SELECT p.*,c.center,ntile(3) OVER (
            PARTITION BY p.topic ORDER BY p.turn_id) segment
        FROM points p JOIN centers c USING(topic) WHERE vector_norm(c.center)>0
    ), anchors AS (
        SELECT DISTINCT ON(topic,segment) topic,turn_id,point
        FROM samples ORDER BY topic,segment,point <=> center,turn_id
    ), days AS (
        SELECT topic,day,sum(point) point
        FROM samples GROUP BY topic,day HAVING vector_norm(sum(point))>0
    ), dispersion AS (
        SELECT topic,count(*) samples,avg(d.point <=> c.center) spread
        FROM days d JOIN centers c USING(topic) GROUP BY topic
    ), stats AS (
        SELECT topic,count(*) indexed,avg(point <=> center) spread
        FROM samples GROUP BY topic
    ), evidence AS (
        SELECT topic,array_agg(point ORDER BY turn_id) anchors,
            array_agg(turn_id ORDER BY turn_id) sources
        FROM anchors GROUP BY topic
    ), saved AS (
        INSERT INTO intelligence.topic_month
        SELECT :build,:month,c.topic,c.turns,c.days,coalesce(s.indexed,0),
            coalesce(d.samples,0),CASE WHEN vector_norm(c.center)>0
                THEN c.center END,s.spread,d.spread,e.anchors,e.sources
        FROM centers c LEFT JOIN stats s USING(topic)
        LEFT JOIN dispersion d USING(topic) LEFT JOIN evidence e USING(topic)
    ), coverage AS (
        SELECT min(day) first_day,max(day) last_day,bool_and(synced AND NOT gap)
            complete FROM intelligence.day_coverage
        WHERE build=:build AND day>=:month AND day<CAST(:month AS
            date)+interval '1 month'
    )
    UPDATE intelligence.analytics_month m SET
        revision=revision+1,published_at=:at,first_day=c.first_day,
            last_day=c.last_day,
        complete=c.complete,turns=(SELECT count(*) FROM turns),
        noise=(SELECT count(*) FROM turns WHERE topic IS NULL),
        indexed=(SELECT count(*) FROM points)
    FROM coverage c WHERE m.build=:build AND m.month=:month
"""


@dataclass(kw_only=True)
class Months:
    session: AsyncSession

    async def pending(self, *, build: int, limit: int) -> list[date]:
        rows = await self.session.scalars(
            text("""
            SELECT month FROM intelligence.analytics_month
            WHERE build=:build AND published_at IS NULL
            ORDER BY month LIMIT :limit FOR UPDATE
        """),
            dict(build=build, limit=limit),
        )

        return list(rows)

    async def publish(self, *, build: int, month: date, at: datetime) -> None:
        await self.session.execute(
            text(publish_month), dict(build=build, month=month, at=at)
        )

    async def connect(
        self, *, build: int, neighbors: int, threshold: float
    ) -> None:
        params = dict(build=build, neighbors=neighbors, threshold=threshold)
        await self.session.execute(
            text("DELETE FROM intelligence.topic_link WHERE build=:build"),
            params,
        )
        await self.session.execute(text(links), params)
        await self.session.execute(text(alerts), params)
        await self.session.execute(
            text("""
            DELETE FROM intelligence.topic_alert a WHERE build=:build AND NOT
                EXISTS (
                SELECT FROM intelligence.topic_link l WHERE (l.build,l.month,
                    l.topic,l.previous,l.parent,l.kind)=
                    (a.build,a.month,a.topic,a.previous,a.parent,a.reason))
        """),
            params,
        )

    async def history(
        self, *, build: int, first: date, last: date, topics: list[int]
    ) -> list[TopicMonth]:
        rows = await self.session.execute(
            text("""
            SELECT m.month,r.topic,r.status,r.title,m.revision,m.published_at,
                m.turns total,m.noise,m.indexed covered,t.turns,t.days,
                    t.indexed,
                t.samples,t.spread,t.day_spread,
                (SELECT jsonb_agg(jsonb_build_array(previous,parent,kind,
                    distance)
                    ORDER BY previous,parent)
                FROM intelligence.topic_link WHERE build=:build AND
                    month=m.month
                    AND topic=r.topic AND previous>=:first) parents,
                (SELECT jsonb_agg(jsonb_build_array(month,topic,kind,distance)
                    ORDER BY month,topic)
                FROM intelligence.topic_link WHERE build=:build AND
                    previous=m.month
                    AND parent=r.topic AND month<=:last) children
            FROM intelligence.analytics_month m
            JOIN intelligence.topic_review r USING(build)
            LEFT JOIN intelligence.topic_month t ON t.build=m.build
                AND t.month=m.month AND t.topic=r.topic
            WHERE m.build=:build AND m.month BETWEEN :first AND :last
                AND r.topic=ANY(CAST(:topics AS bigint[]))
                AND EXISTS (SELECT FROM intelligence.topic_month x
                    WHERE x.build=m.build AND x.topic=r.topic)
            ORDER BY r.topic,m.month
        """),
            dict(build=build, first=first, last=last, topics=topics),
        )

        return [mapper.month(row=row) for row in rows.mappings()]

    async def direction_history(
        self,
        *,
        build: int,
        direction: int,
        first: date,
        last: date,
    ) -> list[TopicMonth]:
        rows = await self.session.execute(
            text(history.timeline),
            dict(
                build=build,
                direction=direction,
                first=first,
                last=last,
            ),
        )

        return [mapper.month(row=row) for row in rows.mappings()]

    async def evidence(
        self,
        *,
        build: int,
        words: int,
    ) -> list[TopicEvidence]:
        rows = await self.session.execute(
            text(evidence),
            dict(
                build=build,
                words=words,
            ),
        )

        return [
            TopicEvidence(
                topic=r.topic,
                early=r.early,
                late=r.late,
            )
            for r in rows
        ]

    async def replace_directions(
        self,
        *,
        build: int,
        version: str,
        membership: dict[int, int],
    ) -> None:
        params = dict(
            build=build,
            topics=list(membership),
            directions=list(membership.values()),
        )
        groups = (
            await self.session.execute(text(history.resolve), params)
        ).all()
        identities = {r.local_id: r.id for r in groups}

        await self.session.execute(
            text(history.review),
            dict(
                build=build,
                ids=list(identities.values()),
                flags=[r.ambiguous for r in groups],
            ),
        )

        await self.session.execute(
            text(
                "DELETE FROM intelligence.direction_member WHERE build=:build"
            ),
            dict(build=build),
        )

        if membership:
            await self.session.execute(
                text("""
                INSERT INTO intelligence.direction_member(build,topic,direction)
                SELECT :build,* FROM unnest(CAST(:topics AS bigint[]),
                    CAST(:directions AS bigint[]))
            """),
                dict(
                    build=build,
                    topics=list(membership),
                    directions=[identities[x] for x in membership.values()],
                ),
            )

        await self.session.execute(
            text("DELETE FROM intelligence.direction_month WHERE build=:build"),
            params,
        )
        await self.session.execute(text(history.publish), params)
        await self.session.execute(text(history.connect), params)

        await self.session.execute(
            text("""
            UPDATE intelligence.analytics_build SET direction_version=:version,
                direction_revision=direction_revision+1,
                    direction_published_at=now()
            WHERE id=:build
        """),
            dict(
                build=build,
                version=version,
            ),
        )
