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
