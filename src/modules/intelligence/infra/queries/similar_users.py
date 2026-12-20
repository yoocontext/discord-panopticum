"""Pair metrics on period aggregates, then a second pass for finalists."""

scores = """
    SELECT a.variant,a.author lhs,b.author rhs,a.turns lhs_turns,b.turns
        rhs_turns,
        a.indexed lhs_indexed,b.indexed rhs_indexed,
        CASE WHEN a.assigned>0 AND b.assigned>0 THEN coalesce(c.overlap,0) END
            topics,
        CASE WHEN vector_norm(a.point)>0 AND vector_norm(b.point)>0
            AND least(a.indexed,b.indexed)>=:minimum
            THEN 1-(a.point <=> b.point) END AS vector,
        1-(abs(a.chars-b.chars)/greatest(a.chars,b.chars,1)
            +abs(a.questions-b.questions)+abs(a.exclamations-b.exclamations)
            +abs(a.multiline-b.multiline))/4 AS style
    FROM pairs p JOIN totals a ON a.author=p.lhs AND a.variant=p.variant
    JOIN totals b ON b.author=p.rhs AND b.variant=p.variant
    LEFT JOIN (
        SELECT p.variant,p.lhs,p.rhs,sum(least(x.share,y.share)) overlap
        FROM pairs p JOIN histogram x ON x.variant=p.variant AND x.author=p.lhs
        JOIN histogram y ON y.variant=p.variant AND y.author=p.rhs
            AND y.topic=x.topic
        GROUP BY p.variant,p.lhs,p.rhs
    ) c ON c.variant=p.variant AND c.lhs=p.lhs AND c.rhs=p.rhs
"""

features = """
    histogram AS (
        SELECT variant,author,topic,sum(turns)::float8/
            sum(sum(turns)) OVER (PARTITION BY variant,author) share
        FROM facts WHERE topic<>0 GROUP BY variant,author,topic
    ), totals AS (
        SELECT variant,author,sum(turns)::bigint turns,sum(indexed)::bigint
            indexed,
            sum(turns) FILTER (WHERE topic<>0)::float8 assigned,
            sum(point) point,sum(chars)::float8/sum(messages) chars,
            sum(questions)::float8/sum(messages) questions,
            sum(exclamations)::float8/sum(messages) exclamations,
            sum(multiline)::float8/sum(messages) multiline
        FROM facts GROUP BY variant,author HAVING sum(turns)>=:minimum
    )
"""


def similarity_sql(*, metric: str) -> str:
    column = {"topics": "topics", "vector": "vector", "style": "style"}[metric]

    return f"""
    WITH source AS MATERIALIZED (
        SELECT author,discussion,topic,sum(turns)::bigint turns,
            sum(indexed)::bigint indexed,sum(point) point,sum(messages)
            messages,sum(chars) chars,sum(questions) questions,
            sum(exclamations) exclamations,sum(multiline) multiline FROM
            intelligence.participation
        WHERE build=:build AND month BETWEEN :first AND :last GROUP BY author,
            discussion,topic
    ), initial AS (
        WITH facts AS (SELECT 0::bigint variant,* FROM source),
        {features}, sample AS (
            SELECT author lhs,lead(author) OVER (ORDER BY md5(author::text),
                author) rhs
            FROM totals WHERE author<>:author
        ), pairs AS (
            SELECT 0 variant,CAST(:author AS bigint) AS lhs,author rhs FROM
                totals WHERE
                author<>:author
            UNION SELECT 0,lhs,rhs FROM sample WHERE rhs IS NOT NULL
        )
        {scores}
    ), best AS (
        SELECT * FROM initial WHERE lhs=:author AND {column} IS NOT NULL
        ORDER BY {column} DESC,rhs LIMIT :limit
    ), shared AS (
        SELECT DISTINCT ON (b.rhs) b.rhs,x.discussion
        FROM best b JOIN source x ON x.author=b.lhs
        JOIN source y ON y.author=b.rhs AND y.discussion=x.discussion
        GROUP BY b.rhs,x.discussion
        ORDER BY b.rhs,sum(x.turns+y.turns) DESC,x.discussion
    ), adjusted AS (
        WITH facts AS (
            SELECT s.rhs variant,f.* FROM shared s
            JOIN source f ON f.author IN (:author,s.rhs) AND
                f.discussion<>s.discussion
        ), {features}, pairs AS (
            SELECT rhs variant,CAST(:author AS bigint) lhs,rhs FROM shared
        )
        {scores}
    ), reference AS (
        SELECT count({column}) n,percentile_cont(0.5) WITHIN GROUP (ORDER BY
            {column}) median,
            percentile_cont(0.9) WITHIN GROUP (ORDER BY {column}) p90
        FROM initial WHERE lhs<>:author AND rhs<>:author
    )
    SELECT b.rhs::text user_id,coalesce(m.nick,m.global_name,m.username) AS
        name,
        b.lhs_turns target_turns,b.rhs_turns turns,b.lhs_indexed
            target_indexed,b.rhs_indexed indexed,
        b.topics,b.vector,b.style,s.discussion::text excluded_discussion_id,
        CASE WHEN z.rhs IS NOT NULL THEN jsonb_build_object(
            'topics',z.topics,'vector',z.vector,'style',z.style,
            'target_turns',z.lhs_turns,'turns',z.rhs_turns) END without_largest,
        r.n reference_pairs,r.median reference_median,r.p90 reference_p90,
        ARRAY(
            SELECT jsonb_build_object('topic_id',x.topic::text,'title',t.title,
                'target_turns',sum(x.turns),'turns',y.volume)
            FROM source x JOIN (
                SELECT topic,sum(turns) volume FROM source WHERE author=b.rhs
                    GROUP BY topic
            ) y USING(topic)
            JOIN intelligence.topic_review t ON t.build=:build AND
                t.topic=x.topic
            WHERE x.author=:author AND x.topic<>0
            GROUP BY x.topic,t.title,y.volume
            ORDER BY least(sum(x.turns),y.volume) DESC,x.topic LIMIT :limit
        ) common_topics
    FROM best b LEFT JOIN shared s USING(rhs)
    LEFT JOIN adjusted z ON z.rhs=b.rhs CROSS JOIN reference r
    JOIN intelligence.analytics_build g ON g.id=:build
    LEFT JOIN discord.member m ON m.guild_id=g.guild_id AND m.user_id=b.rhs
    ORDER BY b.{column} DESC,b.rhs
    """
