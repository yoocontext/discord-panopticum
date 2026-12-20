# Stable catalogue ids can bridge empty months. For new branches compare
# adjacent periods in the original space, with distinct support on both sides.
links = """
    WITH direct AS (
        SELECT n.topic,n.month,p.topic parent,p.month previous
        FROM intelligence.topic_month n CROSS JOIN LATERAL (
            SELECT month,topic FROM intelligence.topic_month
            WHERE build=:build AND topic=n.topic AND month<n.month
            ORDER BY month DESC LIMIT 1
        ) p WHERE n.build=:build
    ), candidates AS (
        SELECT n.topic,n.month,p.topic parent,p.month previous,
            n.center <=> p.center distance
        FROM intelligence.topic_month n CROSS JOIN LATERAL (
            SELECT topic,month,anchors,center,day_spread FROM
                intelligence.topic_month
            WHERE build=:build AND month=n.month-interval '1 month'
                AND topic<>n.topic AND samples>=2
            ORDER BY center <=> n.center,topic LIMIT :neighbors
        ) p
        WHERE n.build=:build AND n.samples>=2
            AND 1-(n.center <=> p.center)>=:threshold
            AND NOT (EXISTS (SELECT FROM intelligence.topic_month
                WHERE build=:build AND month=p.month AND topic=n.topic)
                AND EXISTS (SELECT FROM intelligence.topic_month
                WHERE build=:build AND month=n.month AND topic=p.topic))
            AND (SELECT least(count(DISTINCT x.i),count(DISTINCT y.i))
                FROM unnest(n.anchors) WITH ORDINALITY x(v,i),
                    unnest(p.anchors) WITH ORDINALITY y(v,i)
                WHERE 1-(x.v <=> y.v)>=:threshold)>=2
            AND n.center <=> p.center <= least(n.day_spread,p.day_spread)+1e-6
    ), closest AS (
        SELECT *,min(distance) OVER(PARTITION BY month,topic) best_parent,
            min(distance) OVER(PARTITION BY previous,parent) best_child
        FROM candidates
    ), nearby AS (
        SELECT topic,month,parent,previous FROM closest
        WHERE distance=best_parent OR distance=best_child
    ), edges AS (
        SELECT * FROM direct UNION ALL SELECT * FROM nearby
    ), classified AS (
        SELECT e.*,count(*) OVER (PARTITION BY e.month,e.topic)>1 merged,
            count(*) OVER (PARTITION BY e.previous,e.parent,e.month)>1 split,
            CASE WHEN n.samples>=2 AND p.samples>=2 THEN
                n.center <=> p.center END distance,
            n.day_spread+p.day_spread variation
        FROM edges e JOIN intelligence.topic_month n ON n.build=:build
            AND n.month=e.month AND n.topic=e.topic
        JOIN intelligence.topic_month p ON p.build=:build
            AND p.month=e.previous AND p.topic=e.parent
    )
    INSERT INTO intelligence.topic_link
    SELECT :build,month,topic,previous,parent,
        CASE WHEN merged AND split THEN 'split_merge'
            WHEN merged THEN 'merge' WHEN split THEN 'split'
            WHEN distance>greatest(1-:threshold,variation) THEN 'shift'
            WHEN month>previous+interval '1 month' THEN 'return'
            ELSE 'continuation' END,distance
    FROM classified
"""

# The alert ledger survives a dirty month. Rebuilding the same transition
# after an editor has reviewed it must not discard the new decision.
alerts = """
    WITH fresh AS (
        INSERT INTO intelligence.topic_alert
        SELECT build,month,topic,previous,parent,kind
        FROM intelligence.topic_link WHERE build=:build
            AND kind IN ('split','merge','split_merge','shift')
        ON CONFLICT DO NOTHING RETURNING *
    ), affected AS (
        SELECT topic,reason FROM fresh
        UNION ALL SELECT parent,reason FROM fresh
    )
    UPDATE intelligence.topic_review r SET
        status='needs_review',title=NULL,revision=r.revision+1,reason=a.reason
    FROM (SELECT topic,min(reason) reason FROM affected GROUP BY topic) a
    WHERE r.build=:build AND r.topic=a.topic
"""
