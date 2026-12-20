"""Monthly snapshots scoped to one publication and embedding space."""

from alembic import op

revision = "0015"
down_revision = "0014"


def upgrade() -> None:
    op.execute("ALTER TABLE intelligence.topic_review ADD reason text")
    op.execute("""
        CREATE TABLE intelligence.analytics_month(
            build bigint REFERENCES intelligence.analytics_build ON DELETE
                CASCADE,
            month date,revision bigint NOT NULL DEFAULT 0,
            published_at timestamptz, first_day date,last_day date,
            complete boolean,turns bigint,noise bigint,indexed bigint,
            PRIMARY KEY(build,month)
        )
    """)
    op.execute("""
        CREATE TABLE intelligence.topic_month(
            build bigint,month date,topic bigint,
            turns bigint NOT NULL,days int NOT NULL,indexed bigint NOT NULL,
            samples int NOT NULL,center vector(768),spread float8,
            day_spread float8,anchors vector[],sources bigint[],
            PRIMARY KEY(build,month,topic),
            FOREIGN KEY(build,month) REFERENCES intelligence.analytics_month
                ON DELETE CASCADE
        )
    """)
    op.execute("CREATE INDEX ON intelligence.topic_month(build,topic,month)")
    op.execute("""
        CREATE TABLE intelligence.topic_link(
            build bigint,month date,topic bigint,previous date,parent bigint,
            kind text NOT NULL,distance float8,
            PRIMARY KEY(build,month,topic,previous,parent),
            FOREIGN KEY(build,month,topic) REFERENCES intelligence.topic_month
                ON DELETE CASCADE,
            FOREIGN KEY(build,previous,parent) REFERENCES
                intelligence.topic_month
                ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE INDEX ON intelligence.topic_link(build,previous,parent)
    """)
    op.execute("""
        CREATE TABLE intelligence.topic_alert(
            build bigint,month date,topic bigint,previous date,parent bigint,
            reason text, PRIMARY KEY(build,month,topic,previous,parent,reason),
            FOREIGN KEY(build,month) REFERENCES intelligence.analytics_month
                ON DELETE CASCADE
        )
    """)
    op.execute("""
        INSERT INTO intelligence.analytics_month(build,month)
        SELECT DISTINCT build,date_trunc('month',day::timestamp)
        FROM intelligence.analytics_day
    """)
    op.execute("""
        CREATE FUNCTION intelligence.invalidate_month() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            b bigint := coalesce(NEW.build,OLD.build);
            m date := date_trunc('month',coalesce(NEW.day,OLD.day)::timestamp);
        BEGIN
            IF TG_TABLE_NAME='analytics_day' AND TG_OP='INSERT' THEN
                INSERT INTO intelligence.analytics_month(build,month)
                VALUES (b,m) ON CONFLICT DO NOTHING;
            END IF;
            -- serialize source edits against an in-flight publication, even
            -- when our snapshot still sees the previous dirty marker
            IF TG_TABLE_NAME='analytics_day' AND TG_OP<>'INSERT' THEN
                PERFORM FROM intelligence.analytics_month
                    WHERE build=b AND month=m FOR UPDATE;
            END IF;
            UPDATE intelligence.analytics_month SET published_at=NULL,
                turns=NULL,noise=NULL,indexed=NULL,complete=NULL
            WHERE build=b AND month=m AND published_at IS NOT NULL;
            IF FOUND THEN
                DELETE FROM intelligence.topic_month WHERE build=b AND month=m;
            END IF;
            RETURN NULL;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER invalidate_month AFTER INSERT OR DELETE OR
            UPDATE OF built_at,pending ON intelligence.analytics_day
        FOR EACH ROW EXECUTE FUNCTION intelligence.invalidate_month()
    """)
    # a rebuilt discussion can reassign turns from another month
    op.execute("""
        CREATE TRIGGER invalidate_membership AFTER INSERT OR DELETE
            ON intelligence.topic_day
        FOR EACH ROW EXECUTE FUNCTION intelligence.invalidate_month()
    """)


def downgrade() -> None:
    op.execute("""
        UPDATE intelligence.topic_review SET status='unlabelled'
        WHERE status='needs_review'
    """)
    op.execute("DROP TRIGGER invalidate_month ON intelligence.analytics_day")
    op.execute("DROP TRIGGER invalidate_membership ON intelligence.topic_day")
    op.execute("DROP FUNCTION intelligence.invalidate_month()")
    op.execute("DROP TABLE intelligence.topic_alert")
    op.execute("DROP TABLE intelligence.topic_link")
    op.execute("DROP TABLE intelligence.topic_month")
    op.execute("DROP TABLE intelligence.analytics_month")
    op.execute("ALTER TABLE intelligence.topic_review DROP COLUMN reason")
