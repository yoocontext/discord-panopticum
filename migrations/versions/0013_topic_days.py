"""Daily participation, including unassigned utterances."""

from alembic import op

revision = "0013"
down_revision = "0012"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE intelligence.topic_day(
            build bigint,discussion bigint,day date,author_id bigint,
            turns bigint NOT NULL,
            PRIMARY KEY(build,discussion,day,author_id),
            FOREIGN KEY(build,discussion)
                REFERENCES intelligence.discussion ON DELETE CASCADE
        )
    """)
    op.execute("CREATE INDEX ON intelligence.topic_day(build,day)")
    op.execute("""
        CREATE FUNCTION intelligence.count_turns() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO intelligence.topic_day
            SELECT t.build,t.discussion,t.day,m.author_id,count(*)
            FROM intelligence.turn_line t
            JOIN discord.message m USING(channel_id,message_id)
            WHERE t.build=NEW.build AND t.discussion=NEW.id
                AND t.message_id=t.turn_id
            GROUP BY t.build,t.discussion,t.day,m.author_id;
            RETURN NULL;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER count_turns AFTER INSERT ON intelligence.discussion
        FOR EACH ROW EXECUTE FUNCTION intelligence.count_turns()
    """)
    op.execute("""
        INSERT INTO intelligence.topic_day
        SELECT t.build,t.discussion,t.day,m.author_id,count(*)
        FROM intelligence.turn_line t
        JOIN discord.message m USING(channel_id,message_id)
        JOIN intelligence.discussion d ON d.build=t.build AND t.discussion=d.id
        WHERE t.message_id=t.turn_id
        GROUP BY t.build,t.discussion,t.day,m.author_id
    """)
    op.execute("""
        CREATE VIEW intelligence.daily_share AS
        WITH daily AS (
            SELECT a.build,a.day,d.topic,sum(a.turns)::bigint turns
            FROM intelligence.topic_day a
            JOIN intelligence.discussion d ON d.build=a.build AND
                d.id=a.discussion
            GROUP BY a.build,a.day,d.topic
        )
        SELECT *,turns::float8/sum(turns) OVER (PARTITION BY build,day) AS share
        FROM daily
    """)


def downgrade() -> None:
    op.execute("DROP VIEW intelligence.daily_share")
    op.execute("DROP TRIGGER count_turns ON intelligence.discussion")
    op.execute("DROP FUNCTION intelligence.count_turns()")
    op.execute("DROP TABLE intelligence.topic_day")
