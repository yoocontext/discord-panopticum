"""Track utterance boundaries independently of fetch pages."""

from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade() -> None:
    op.execute(
        "ALTER TABLE intelligence.analytics_day "
        "ADD pending boolean NOT NULL DEFAULT false"
    )
    op.execute(
        "CREATE INDEX ON intelligence.analytics_day(build,day,channel_id) "
        "WHERE pending"
    )
    op.execute("""
        CREATE TABLE intelligence.turn_line(
            build bigint, channel_id bigint, day date NOT NULL,
            message_id bigint, turn_id bigint NOT NULL,
            PRIMARY KEY(build,channel_id,message_id),
            FOREIGN KEY(build,channel_id,day)
                REFERENCES intelligence.analytics_day ON DELETE CASCADE
        )
    """)
    op.execute("CREATE INDEX ON intelligence.turn_line(build,channel_id,day)")
    op.execute("CREATE INDEX ON intelligence.turn_line(build,turn_id)")
    op.execute("""
        CREATE FUNCTION intelligence.queue_turns() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP='DELETE' OR NEW.built_at IS NULL THEN
                DELETE FROM intelligence.turn_line
                WHERE (build,channel_id,day)=(OLD.build,OLD.channel_id,OLD.day);
                IF FOUND THEN
                    UPDATE intelligence.analytics_day SET pending=true
                    WHERE build=OLD.build AND channel_id=OLD.channel_id
                        AND day=OLD.day+1;
                END IF;

            END IF;
            RETURN CASE WHEN TG_OP='DELETE' THEN OLD ELSE NEW END;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER queue_turns AFTER UPDATE OF built_at OR DELETE
        ON intelligence.analytics_day FOR EACH ROW
        EXECUTE FUNCTION intelligence.queue_turns()
    """)
    op.execute("""
        CREATE TRIGGER queue_replies AFTER UPDATE OF reply_to_id
        ON discord.message FOR EACH ROW EXECUTE FUNCTION
            intelligence.invalidate_day()
    """)
    op.execute("""
        CREATE FUNCTION intelligence.queue_gaps() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE intelligence.analytics_day d SET pending=true
            FROM intelligence.analytics_build b
            WHERE b.id=d.build AND EXISTS (
                SELECT FROM (VALUES
                    (OLD.guild_id,OLD.channel_id,OLD.scope,OLD.from_at,
                        OLD.until_at),
                    (NEW.guild_id,NEW.channel_id,NEW.scope,NEW.from_at,
                        NEW.until_at)
                ) g(guild,channel,scope,start_at,end_at)
                WHERE g.scope=1 AND b.guild_id=g.guild
                AND (g.channel IS NULL OR g.channel=d.channel_id)
                AND d.day>=(g.start_at AT TIME ZONE 'UTC')::date
                AND (g.end_at IS NULL OR d.day<=(g.end_at AT TIME ZONE
                    'UTC')::date+1)
            );
            RETURN NULL;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER queue_gaps AFTER INSERT OR UPDATE OR DELETE
        ON discord.sync_gap FOR EACH ROW EXECUTE FUNCTION
            intelligence.queue_gaps()
    """)
    op.execute("""
        UPDATE intelligence.analytics_day d SET pending=true
        WHERE EXISTS (SELECT FROM intelligence.activity a
            WHERE (a.build,a.channel_id,a.day)=(d.build,d.channel_id,d.day))
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER queue_gaps ON discord.sync_gap")
    op.execute("DROP FUNCTION intelligence.queue_gaps()")
    op.execute("DROP TRIGGER queue_replies ON discord.message")
    op.execute("DROP TRIGGER queue_turns ON intelligence.analytics_day")
    op.execute("DROP FUNCTION intelligence.queue_turns()")
    op.execute("DROP TABLE intelligence.turn_line")
    op.execute("ALTER TABLE intelligence.analytics_day DROP COLUMN pending")
