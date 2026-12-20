# Only reciprocal strict majorities can inherit an existing identity.
resolve = """
    WITH incoming AS (
        SELECT * FROM unnest(CAST(:topics AS bigint[]),CAST(:directions AS
            bigint[])) n(topic,local_id)
    ), old AS (
        SELECT *,count(*) OVER (PARTITION BY direction) size
        FROM intelligence.direction_member WHERE build=:build
    ), overlap AS (
        SELECT local_id,direction,count(*) shared,max(size) size,
            sum(count(*)) OVER (PARTITION BY local_id) incoming_size
        FROM incoming LEFT JOIN old USING(topic)
        GROUP BY local_id,direction
    ), matches AS (
        SELECT local_id,max(direction) FILTER (
            WHERE shared*2>size AND shared*2>incoming_size) retained,
            count(direction) origins
        FROM overlap GROUP BY local_id
    )
    SELECT local_id,coalesce(retained,nextval('intelligence.direction_id')) id,
        origins>1 OR (origins>0 AND retained IS NULL) ambiguous
    FROM matches ORDER BY local_id
"""

review = """
    INSERT INTO intelligence.direction_review AS r(build,topic,status,reason)
    SELECT :build,id,CASE WHEN ambiguous THEN 'needs_review' ELSE 'unlabelled'
        END,
        CASE WHEN ambiguous THEN 'regrouped' END
    FROM unnest(CAST(:ids AS bigint[]),CAST(:flags AS boolean[])) n(id,
        ambiguous)
    ON CONFLICT(build,topic) DO UPDATE SET revision=r.revision+1,
        title=CASE WHEN excluded.reason IS NULL THEN r.title END,
        status=CASE WHEN excluded.reason IS NULL THEN r.status ELSE
            excluded.status END,
        reason=coalesce(excluded.reason,r.reason)
"""

publish = """
    INSERT INTO intelligence.direction_month
    SELECT t.build,t.month,g.direction,array_agg(t.topic ORDER BY t.topic),
        sum(t.turns),sum(t.indexed),
        CASE WHEN vector_norm(sum(t.center))>0 THEN
            l2_normalize(sum(t.center)) END
    FROM intelligence.topic_month t JOIN intelligence.direction_member g
        USING(build,topic)
    WHERE t.build=:build GROUP BY t.build,t.month,g.direction
"""

connect = """
    WITH prior AS (
        SELECT month,direction,lag(month) OVER (PARTITION BY direction ORDER
            BY month) previous
        FROM intelligence.direction_month WHERE build=:build
    ), edges AS (
        SELECT month,direction,previous,direction parent FROM prior WHERE
            previous IS NOT NULL
        UNION
        SELECT l.month,g.direction,l.previous,p.direction
        FROM intelligence.topic_link l
        JOIN intelligence.direction_member g USING(build,topic)
        JOIN intelligence.direction_member p ON p.build=l.build AND
            p.topic=l.parent
        WHERE l.build=:build AND g.direction<>p.direction
            AND l.month=l.previous+interval '1 month'
            AND NOT (EXISTS (SELECT FROM intelligence.direction_month
                WHERE build=:build AND month=l.previous AND
                    direction=g.direction)
                AND EXISTS (SELECT FROM intelligence.direction_month
                WHERE build=:build AND month=l.month AND direction=p.direction))
    ), degrees AS (
        SELECT *,count(*) OVER (PARTITION BY month,direction,previous)>1 merged,
            count(*) OVER (PARTITION BY previous,parent,month)>1 split
        FROM edges
    )
    INSERT INTO intelligence.direction_link
    SELECT :build,e.month,e.direction,e.previous,e.parent,
        CASE WHEN merged AND split THEN 'split_merge'
            WHEN merged THEN 'merge' WHEN split THEN 'split'
            WHEN e.direction<>e.parent THEN 'transition'
            WHEN e.month>e.previous+interval '1 month' THEN 'return'
            ELSE 'continuation' END,
        CASE WHEN c.indexed=c.turns AND p.indexed=p.turns THEN c.center <=>
            p.center END
    FROM degrees e JOIN intelligence.direction_month c
        ON c.build=:build AND c.month=e.month AND c.direction=e.direction
    JOIN intelligence.direction_month p
        ON p.build=:build AND p.month=e.previous AND p.direction=e.parent
"""

timeline = """
    SELECT m.month,r.topic,r.status,r.title,b.direction_revision revision,
        b.direction_published_at published_at,m.turns total,m.noise,
        m.indexed covered,t.turns,t.members,t.indexed,
        NULL days,NULL samples,NULL spread,NULL day_spread,
        (SELECT jsonb_agg(jsonb_build_array(previous,parent,kind,distance)
            ORDER BY previous,parent)
        FROM intelligence.direction_link WHERE build=:build AND month=m.month
            AND direction=r.topic AND previous>=:first) parents,
        (SELECT jsonb_agg(jsonb_build_array(month,direction,kind,distance)
            ORDER BY month,direction)
        FROM intelligence.direction_link WHERE build=:build AND previous=m.month
            AND parent=r.topic AND month<=:last) children
    FROM intelligence.analytics_month m
    JOIN intelligence.analytics_build b ON b.id=m.build
    JOIN intelligence.direction_review r ON r.build=m.build AND
        r.topic=:direction
    LEFT JOIN intelligence.direction_month t ON t.build=m.build
        AND t.month=m.month AND t.direction=r.topic
    WHERE m.build=:build AND m.month BETWEEN :first AND :last
        AND EXISTS (SELECT FROM intelligence.direction_member x
            WHERE x.build=m.build AND x.direction=r.topic)
    ORDER BY m.month
"""
