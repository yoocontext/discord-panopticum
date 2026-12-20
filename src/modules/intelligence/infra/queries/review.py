from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from modules.intelligence.application.contracts.analytics import (
    Overview,
    boundary,
)
from modules.intelligence.application.contracts.review import Candidate
from modules.intelligence.infra.queries.mappers import review as mapper

queue_sql = """
    WITH activity AS (
        SELECT discussion,author_id FROM intelligence.topic_day
        WHERE build=:build AND day BETWEEN :first AND :last
            AND day<>ALL(CAST(:edges AS date[]))
        UNION ALL
        SELECT t.discussion,m.author_id FROM intelligence.turn_line t
        JOIN discord.message m USING(channel_id,message_id)
        WHERE t.build=:build AND t.day=ANY(CAST(:edges AS date[]))
            AND t.turn_id=t.message_id AND t.turn_id>=:lo AND t.turn_id<:hi
            AND NOT EXISTS (SELECT FROM intelligence.turn_line x
                WHERE x.build=t.build AND x.turn_id=t.turn_id AND
                    x.message_id>=:hi)
    ), cards AS (
        SELECT r.topic,r.revision,r.reason,count(DISTINCT a.discussion)
            discussions,
            count(DISTINCT a.author_id) authors
        FROM activity a JOIN intelligence.{source} d ON d.id=a.discussion
            AND d.build=:build
        JOIN intelligence.{level}_review r USING(build,topic)
        WHERE (CAST(:topic AS bigint) IS NULL AND (r.status=:status OR
            (:status='pending' AND r.status IN ('unlabelled',
                'needs_review')))) OR
            r.topic=:topic
        GROUP BY r.topic,r.revision,r.reason
    ), counted AS (
        SELECT *,count(*) OVER () remaining FROM cards
    )
    SELECT * FROM counted
    WHERE CAST(:authors AS bigint) IS NULL OR (-authors,topic)>(-:authors,
        :previous)
    ORDER BY authors DESC,topic LIMIT :limit
"""


@dataclass(kw_only=True)
class ReviewQueries:
    session: AsyncSession

    async def queue(
        self,
        *,
        build: int,
        window: Overview,
        status: str,
        topic: int | None,
        direction: bool,
        after: tuple[int, int] | None,
        limit: int,
    ) -> list[Candidate]:
        rows = await self.session.execute(
            text(
                queue_sql.format(
                    source="direction_source" if direction else "discussion",
                    level="direction" if direction else "topic",
                )
            ),
            dict(
                build=build,
                first=window.first,
                last=window.last,
                # a complete last day may end mid-utterance at midnight
                edges=sorted({*window.edges, window.last}),
                lo=boundary(at=window.period.start),
                hi=boundary(at=window.period.end),
                topic=topic,
                status=status,
                limit=limit,
                authors=after[0] if after else None,
                previous=after[1] if after else 0,
            ),
        )

        return [mapper.candidate(row=row) for row in rows.mappings()]

    async def decide(
        self,
        *,
        build: int,
        topic: int,
        editor: int,
        direction: bool,
        expected: int,
        status: str,
        title: str | None,
    ) -> int | None:
        level = "direction" if direction else "topic"
        source = "direction_source" if direction else "discussion"
        params = dict(
            build=build,
            topic=topic,
            editor=editor,
            expected=expected,
            status=status,
            title=title,
        )
        revision = await self.session.scalar(
            text(f"""
            WITH changed AS (
                UPDATE intelligence.{level}_review r SET
                    revision=revision+1,status=:status,title=:title,reason=NULL
                WHERE build=:build AND topic=:topic AND revision=:expected
                    AND EXISTS (SELECT FROM intelligence.{source}
                        WHERE build=:build AND topic=:topic)
                RETURNING build,topic,revision,status,title
            )
            INSERT INTO intelligence.{level}_decision(build,topic,revision,
                editor,status,title)
            SELECT build,topic,revision,:editor,status,title FROM changed
            RETURNING revision
        """),
            params,
        )

        if revision is not None:
            return int(revision)

        # a concurrent writer may have committed while the update waited
        row = (
            await self.session.execute(
                text(f"""
            SELECT r.revision, d.editor=:editor AND d.status=:status
                AND d.title IS NOT DISTINCT FROM CAST(:title AS text) AS replay
            FROM intelligence.{level}_review r
            JOIN intelligence.{source} c USING(build,topic)
            LEFT JOIN intelligence.{level}_decision d
                USING(build,topic,revision)
            WHERE r.build=:build AND r.topic=:topic LIMIT 1
        """),
                params,
            )
        ).first()

        if row is None:
            raise PermissionError

        return (
            int(row.revision)
            if row.replay and row.revision == expected + 1
            else None
        )
