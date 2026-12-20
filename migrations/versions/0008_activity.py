"""Store per-author daily counts and unnormalized text vector sums."""

from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION intelligence.day_id(d date) RETURNS bigint
        LANGUAGE sql IMMUTABLE STRICT AS $$
            SELECT ((d-date '2015-01-01')::bigint*86400000)<<22
        $$
    """)
    op.execute("""
        CREATE TABLE intelligence.activity (
            build bigint, channel_id bigint, day date, author_id bigint,
            messages bigint NOT NULL, texts bigint NOT NULL,
            indexed bigint NOT NULL, failed bigint NOT NULL,
            vector_sum vector(768),
            PRIMARY KEY(build,channel_id,day,author_id),
            FOREIGN KEY(build,channel_id,day)
              REFERENCES intelligence.analytics_day ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE VIEW intelligence.day_coverage AS
        SELECT d.*,coalesce(s.state=2 AND NOT s.revisit
            AND s.verified_at IS NOT NULL
            AND s.since_id<=intelligence.day_id(d.day),false) AS synced,
            EXISTS (
                SELECT FROM discord.sync_gap g
                WHERE g.scope=1 AND g.guild_id=b.guild_id
                AND (g.channel_id=d.channel_id OR g.channel_id IS NULL)
                AND g.from_at<(d.day+1)::timestamp AT TIME ZONE 'UTC'
                AND (g.until_at IS NULL OR
                    g.until_at>d.day::timestamp AT TIME ZONE 'UTC')
            ) AS gap
        FROM intelligence.analytics_day d
        JOIN intelligence.analytics_build b ON b.id=d.build
        LEFT JOIN discord.channel_sync s USING(channel_id)
    """)
    op.execute("""
        CREATE VIEW intelligence.text_fact AS
        SELECT m.channel_id,m.message_id,m.author_id,
            coalesce(m.content ~ '[^[:space:]]',false) AS has_text,
            e.profile,e.embedding,e.failure
        FROM discord.message m LEFT JOIN intelligence.embedding e
          ON (e.channel_id,e.message_id)=(m.channel_id,m.message_id)
          AND e.attachment_id IS NULL
          AND m.content ~ '[^[:space:]]'
          AND e.version=sha256(convert_to(m.content,'UTF8'))
    """)


def downgrade() -> None:
    op.execute("DROP VIEW intelligence.text_fact")
    op.execute("DROP VIEW intelligence.day_coverage")
    op.execute("DROP TABLE intelligence.activity")
    op.execute("DROP FUNCTION intelligence.day_id(date)")
