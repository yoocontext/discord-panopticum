evidence = """
    WITH background AS (
        SELECT avg(center) point FROM intelligence.discussion
        WHERE build=:build
    ), daily AS (
        SELECT topic,(id>>22)/86400000 AS day,avg(center) point
        FROM intelligence.discussion
        WHERE build=:build AND topic IS NOT NULL AND center IS NOT NULL
            AND cardinality(terms)>=:words
        GROUP BY topic,day
    ), halves AS (
        SELECT *,ntile(2) OVER (PARTITION BY topic ORDER BY day) part
        FROM daily
    )
    SELECT topic,
        (avg(point) FILTER (WHERE part=1) -
            (SELECT point FROM background))::real[] early,
        (avg(point) FILTER (WHERE part=2) -
            (SELECT point FROM background))::real[] late
    FROM halves GROUP BY topic HAVING count(*)>=2 ORDER BY topic
"""
