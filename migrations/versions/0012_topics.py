"""Incremental, publication-local topic catalogue."""

from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade() -> None:
    op.execute("CREATE SEQUENCE intelligence.topic_id")
    op.execute("""
        CREATE TABLE intelligence.discussion(
            build bigint REFERENCES intelligence.analytics_build ON DELETE
                CASCADE,
            id bigint, topic bigint, channel_id bigint NOT NULL,
            last_id bigint NOT NULL, turns bigint NOT NULL,
            center vector(768), anchors vector[], terms text[] NOT NULL,
            PRIMARY KEY(build,id)
        )
    """)
    op.execute("""
        CREATE INDEX ON intelligence.discussion USING hnsw(center
            vector_cosine_ops)
        WHERE topic IS NOT NULL AND center IS NOT NULL
    """)
    op.execute("CREATE INDEX ON intelligence.discussion USING gin(terms)")
    op.execute("CREATE INDEX ON intelligence.discussion(build,topic,id)")
    op.execute("""
        CREATE TABLE intelligence.topic_queue(
            build bigint REFERENCES intelligence.analytics_build ON DELETE
                CASCADE,
            id bigint, old_topic bigint, PRIMARY KEY(build,id)
        )
    """)
    op.execute("""
        CREATE FUNCTION intelligence.queue_discussions() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO intelligence.topic_queue(build,id,old_topic)
            SELECT DISTINCT c.build,c.discussion,d.topic
            FROM changed c LEFT JOIN intelligence.discussion d
                ON (d.build,d.id)=(c.build,c.discussion)
            JOIN intelligence.analytics_build b ON b.id=c.build
            WHERE c.discussion IS NOT NULL
            ORDER BY c.build,c.discussion ON CONFLICT(build,id) DO UPDATE
                SET old_topic=coalesce(intelligence.topic_queue.old_topic,
                    excluded.old_topic);

            DELETE FROM intelligence.discussion d USING changed c
            WHERE (d.build,d.id)=(c.build,c.discussion);
            RETURN NULL;
        END
        $$
    """)
    for event, rows in (("insert", "NEW"), ("delete", "OLD")):
        op.execute(f"""
            CREATE TRIGGER topics_{event} AFTER {event} ON
                intelligence.turn_line
            REFERENCING {rows} TABLE AS changed FOR EACH STATEMENT
            EXECUTE FUNCTION intelligence.queue_discussions()
        """)
    op.execute("""
        INSERT INTO intelligence.topic_queue(build,id)
        SELECT DISTINCT build,discussion FROM intelligence.turn_line
        WHERE discussion IS NOT NULL
    """)
    op.execute("""
        CREATE VIEW intelligence.topic AS
        SELECT build,topic,count(*) discussions,
            CASE WHEN count(*)>=3 AND count(DISTINCT (id>>22)/86400000)>1
                    THEN 'recurring'
                WHEN count(*)>1 THEN 'candidate'
                ELSE 'episode' END AS kind
        FROM intelligence.discussion WHERE topic IS NOT NULL GROUP BY build,
            topic
    """)


def downgrade() -> None:
    op.execute("DROP VIEW intelligence.topic")
    for event in ("insert", "delete"):
        op.execute(f"DROP TRIGGER topics_{event} ON intelligence.turn_line")
    op.execute("DROP FUNCTION intelligence.queue_discussions()")
    op.execute("DROP TABLE intelligence.topic_queue")
    op.execute("DROP TABLE intelligence.discussion")
    op.execute("DROP SEQUENCE intelligence.topic_id")
