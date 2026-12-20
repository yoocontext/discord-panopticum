origins_sql = """
    WITH facts AS MATERIALIZED (
        SELECT month,topic,author,discussion,first_turn,turns,
            min(month) OVER (PARTITION BY topic,author) debut,
            min(first_turn) OVER (PARTITION BY topic) first_seen
        FROM intelligence.participation
        WHERE build=:build AND month BETWEEN :first AND :last
    ), activity AS (
        SELECT month,author,sum(turns) volume,sum(sum(turns)) OVER (PARTITION
            BY month) total
        FROM facts GROUP BY month,author
    ), monthly AS (
        SELECT f.month,topic,sum(turns) volume,sum(turns)/max(a.total) share,
            count(DISTINCT f.author) authors,
            count(DISTINCT f.author) FILTER (WHERE debut=f.month AND
                discussion>=intelligence.day_id(f.month)) newcomers,
            count(DISTINCT discussion) FILTER (WHERE debut=f.month AND
                discussion>=intelligence.day_id(f.month)) discussions,
            min(first_turn) FILTER (WHERE debut=f.month AND
                discussion>=intelligence.day_id(f.month)) adoption
        FROM facts f JOIN activity a USING(month,author)
        WHERE topic<>0 GROUP BY f.month,topic
    ), growth AS (
        SELECT e.month,e.topic,e.volume before_turns,g.volume after_turns,
            g.newcomers,g.discussions,g.adoption
        FROM monthly e JOIN monthly g ON g.topic=e.topic
            AND g.month=e.month+interval '1 month'
        WHERE g.volume>e.volume AND g.share>e.share AND g.authors>e.authors
            AND g.newcomers>=2 AND g.discussions>=2
            AND NOT (e.month=ANY(CAST(:gaps AS date[])) OR
                g.month=ANY(CAST(:gaps AS date[])))
    ), episodes AS (
        SELECT DISTINCT ON (f.author,f.month,f.topic) f.author,g.*,f.discussion,
            f.first_turn,f.first_turn=f.first_seen first_observed,
            a.volume/a.total activity_share
        FROM facts f JOIN growth g USING(month,topic) JOIN activity a
            USING(month,author)
        ORDER BY f.author,f.month,f.topic,f.first_turn
    ), exposure AS (
        SELECT author,count(DISTINCT (month,topic)) opportunities
        FROM facts WHERE topic<>0
            AND month+interval '1 month'<=:last
            AND NOT (month=ANY(CAST(:gaps AS date[])) OR
                (month+interval '1 month')::date=ANY(CAST(:gaps AS date[])))
        GROUP BY author
    ), stats AS (
        SELECT author,count(*) early_events,count(DISTINCT topic) early_topics
            FROM episodes GROUP BY author
    )
    SELECT e.author::text user_id,coalesce(m.nick,m.global_name,m.username) AS
        name,
        e.topic::text topic_id,t.title,e.month::text early_month,
            e.discussion::text discussion_id,
        e.first_turn::text first_turn_id,e.first_observed,
            e.before_turns::bigint,e.after_turns::bigint,
        e.newcomers,e.discussions,((e.adoption>>22)-(e.first_turn>>22))/1000
            delay_seconds,
        s.early_events,s.early_topics,e.activity_share::float8,x.opportunities,
        s.early_events::float8/x.opportunities early_rate,
        (SELECT count(*)::float8 FROM episodes)/
            (SELECT sum(opportunities)::float8 FROM exposure) server_rate
    FROM episodes e JOIN stats s USING(author)
    JOIN exposure x USING(author)
    JOIN intelligence.topic_review t ON t.build=:build AND t.topic=e.topic
    JOIN intelligence.analytics_build b ON b.id=:build
    LEFT JOIN discord.member m ON m.guild_id=b.guild_id AND m.user_id=e.author
    WHERE CAST(:topic AS bigint) IS NULL OR e.topic=:topic
    ORDER BY s.early_topics DESC,early_rate DESC,e.first_observed DESC,
        e.first_turn
    LIMIT :limit
"""
