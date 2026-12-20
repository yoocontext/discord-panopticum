# Only boundary days need individual utterance starts.
facts_sql = """
    WITH activity AS (
        SELECT a.discussion,a.day,a.author_id,a.turns
        FROM intelligence.topic_day a
        WHERE a.build=:build AND a.day BETWEEN :first AND :last
            AND a.day<>ALL(CAST(:edges AS date[]))
        UNION ALL
        SELECT t.discussion,t.day,m.author_id,count(*)
        FROM intelligence.turn_line t JOIN discord.message m
            USING(channel_id,message_id)
        WHERE t.build=:build AND t.day=ANY(CAST(:edges AS date[]))
            AND t.turn_id=t.message_id AND t.turn_id>=:lo AND t.turn_id<:hi
        GROUP BY t.discussion,t.day,m.author_id
    ), facts AS MATERIALIZED (
        SELECT a.*,d.topic,d.channel_id
        FROM activity a JOIN intelligence.discussion d
            ON d.build=:build AND d.id=a.discussion
    )
"""

baseline_sql = f"""
    {facts_sql}
    SELECT CASE WHEN topic=ANY(CAST(:topics AS bigint[])) THEN topic END id,
        sum(turns)::bigint turns FROM facts GROUP BY 1
"""

ranking_sql = f"""
    {facts_sql}, top AS (
        SELECT topic,sum(turns) turns,
            count(DISTINCT discussion) FILTER(
                WHERE discussion>=:lo AND discussion<:hi) discussions,
            count(DISTINCT author_id) authors,count(DISTINCT day) days,
            array_agg(DISTINCT channel_id ORDER BY channel_id) channels
        FROM facts WHERE topic IS NOT NULL AND
            (CAST(:topic AS bigint) IS NULL OR topic=:topic)
        GROUP BY topic ORDER BY turns DESC,topic LIMIT :limit
    ), daily AS (
        SELECT topic,day,sum(turns) turns
        FROM facts WHERE topic IN (SELECT topic FROM top) GROUP BY topic,day
        UNION ALL
        SELECT NULL,day,sum(turns) FROM facts GROUP BY day
    ), buckets AS (
        SELECT topic,date_trunc(:unit,day::timestamp)::date bucket,
            sum(turns) turns
        FROM daily GROUP BY topic,bucket
    ), series AS (
        SELECT topic,jsonb_object_agg(bucket,turns) volume,sum(turns) turns
        FROM buckets GROUP BY topic
    ), peaks AS (
        SELECT DISTINCT ON (topic) topic,day
        FROM daily ORDER BY topic,turns DESC,day
    )
    SELECT s.topic,s.volume,s.turns,t.discussions,t.authors,t.days,t.channels,
        p.day peak,k.kind,r.status,r.title,r.revision,g.direction
    FROM series s JOIN top t USING(topic) JOIN peaks p USING(topic)
    JOIN intelligence.topic k ON k.build=:build AND k.topic=s.topic
    JOIN intelligence.topic_review r ON r.build=:build AND r.topic=s.topic
    LEFT JOIN intelligence.direction_member g
        ON g.build=:build AND g.topic=s.topic
    UNION ALL
    SELECT NULL,volume,turns,0,0,0,ARRAY[]::bigint[],:first,
        NULL,NULL,NULL,NULL,NULL
    FROM series WHERE topic IS NULL
    ORDER BY turns DESC,topic NULLS FIRST
"""

directions_sql = f"""
    {facts_sql}, volumes AS MATERIALIZED (
        SELECT g.direction,g.topic,
            date_trunc(:unit,f.day::timestamp)::date bucket,
            sum(f.turns)::bigint turns
        FROM facts f JOIN intelligence.direction_member g
            ON g.build=:build AND g.topic=f.topic
        WHERE CAST(:direction AS bigint) IS NULL OR g.direction=:direction
        GROUP BY g.direction,g.topic,bucket
    ), leaders AS (
        SELECT direction,sum(turns) total FROM volumes GROUP BY direction
        ORDER BY total DESC,direction LIMIT :limit
    ), members AS (
        SELECT direction,topic,sum(turns) turns,
            jsonb_object_agg(bucket,turns) volume
        FROM volumes JOIN leaders USING(direction) GROUP BY direction,topic
    )
    SELECT g.direction,g.topic,r.title,r.status,m.turns,m.volume,
        v.title group_title,v.status group_status,v.revision
    FROM intelligence.direction_member g JOIN leaders USING(direction)
    JOIN intelligence.topic_review r USING(build,topic)
    JOIN intelligence.direction_review v ON v.build=g.build AND
        v.topic=g.direction
    LEFT JOIN members m ON m.direction=g.direction AND m.topic=g.topic
    WHERE g.build=:build
    ORDER BY total DESC,g.direction,m.turns DESC NULLS LAST,g.topic
"""
