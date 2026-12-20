"""Invalidate every publication affected by a source change."""

from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE intelligence.analytics_build
            ADD COLUMN scheduled_from date, ADD COLUMN scheduled_to date
    """)
    op.execute("""
        CREATE INDEX analytics_source_day
        ON intelligence.analytics_day(channel_id,day)
    """)
    op.execute("""
        CREATE FUNCTION intelligence.invalidate_day() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            c bigint;
            d date;
        BEGIN
            IF TG_TABLE_NAME='embedding' THEN
                IF coalesce(NEW.attachment_id,OLD.attachment_id) IS NOT NULL
                THEN
                    RETURN NULL;
                END IF;
            END IF;

            IF TG_OP='DELETE' THEN
                c:=OLD.channel_id;
                d:=date '2015-01-01'+((OLD.message_id>>22)/86400000)::int;
            ELSE
                c:=NEW.channel_id;
                d:=date '2015-01-01'+((NEW.message_id>>22)/86400000)::int;
            END IF;

            -- serialize with the first publication of new queue rows
            PERFORM pg_advisory_xact_lock_shared(720631,1);
            UPDATE intelligence.analytics_day SET built_at=NULL
                WHERE channel_id=c AND day=d;

            IF FOUND THEN
                DELETE FROM intelligence.activity
                    WHERE channel_id=c AND day=d;
            END IF;

            RETURN NULL;
        END
        $$
    """)
    op.execute("""
        CREATE INDEX activity_source_day
        ON intelligence.activity(channel_id,day)
    """)
    op.execute("""
        CREATE TRIGGER invalidate_activity
        AFTER INSERT OR DELETE OR UPDATE OF content,author_id
        ON discord.message FOR EACH ROW
        EXECUTE FUNCTION intelligence.invalidate_day()
    """)
    op.execute("""
        CREATE TRIGGER invalidate_activity
        AFTER INSERT OR DELETE OR UPDATE ON intelligence.embedding
        FOR EACH ROW EXECUTE FUNCTION intelligence.invalidate_day()
    """)
    op.execute("DELETE FROM intelligence.activity")
    op.execute("UPDATE intelligence.analytics_day SET built_at=NULL")


def downgrade() -> None:
    op.execute("""
        ALTER TABLE intelligence.analytics_build
            DROP COLUMN scheduled_from, DROP COLUMN scheduled_to
    """)
    op.execute("DROP TRIGGER invalidate_activity ON intelligence.embedding")
    op.execute("DROP TRIGGER invalidate_activity ON discord.message")
    op.execute("DROP FUNCTION intelligence.invalidate_day()")
    op.execute("DROP INDEX intelligence.activity_source_day")
    op.execute("DROP INDEX intelligence.analytics_source_day")
