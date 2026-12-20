"""Publication-local editorial state and immutable decision history."""

from alembic import op

revision = "0014"
down_revision = "0013"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE intelligence.topic_review(
            build bigint REFERENCES intelligence.analytics_build ON DELETE
                CASCADE,
            topic bigint, revision bigint NOT NULL DEFAULT 1,
            status text NOT NULL DEFAULT 'unlabelled', title text,
            PRIMARY KEY(build,topic)
        )
    """)
    op.execute("""
        CREATE TABLE intelligence.topic_decision(
            build bigint,topic bigint,revision bigint,editor bigint NOT NULL,
            status text NOT NULL,title text, saved_at timestamptz NOT NULL
                DEFAULT now(),
            PRIMARY KEY(build,topic,revision),
            FOREIGN KEY(build,topic) REFERENCES intelligence.topic_review ON
                DELETE CASCADE
        )
    """)
    op.execute("""
        INSERT INTO intelligence.topic_review(build,topic)
        SELECT build,topic FROM intelligence.topic
    """)
    op.execute("""
        CREATE FUNCTION intelligence.revise_topic() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP='UPDATE' AND NEW.topic IS NOT DISTINCT FROM OLD.topic THEN
                RETURN NULL;
            END IF;
            IF TG_OP<>'INSERT' AND OLD.topic IS NOT NULL THEN
                UPDATE intelligence.topic_review SET revision=revision+1
                WHERE build=OLD.build AND topic=OLD.topic;
            END IF;
            IF TG_OP<>'DELETE' AND NEW.topic IS NOT NULL THEN
                INSERT INTO intelligence.topic_review(build,topic)
                VALUES(NEW.build,NEW.topic)
                ON CONFLICT(build,topic) DO UPDATE
                SET revision=intelligence.topic_review.revision+1;
            END IF;
            RETURN NULL;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER revise_topic AFTER INSERT OR UPDATE OF topic OR DELETE
        ON intelligence.discussion
        FOR EACH ROW EXECUTE FUNCTION intelligence.revise_topic()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER revise_topic ON intelligence.discussion")
    op.execute("DROP FUNCTION intelligence.revise_topic()")
    op.execute("DROP TABLE intelligence.topic_decision")
    op.execute("DROP TABLE intelligence.topic_review")
