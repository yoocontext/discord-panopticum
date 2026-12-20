"""Discord history, cursors and coverage."""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.execute("CREATE SCHEMA discord")
    op.execute("""
        CREATE TABLE discord.guild (
            guild_id bigint PRIMARY KEY,
            name text NOT NULL,
            state smallint NOT NULL,
            voice_verified_at timestamptz
        )
    """)
    op.execute("""
        CREATE TABLE discord.channel (
            channel_id bigint PRIMARY KEY,
            guild_id bigint NOT NULL REFERENCES discord.guild ON DELETE CASCADE,
            parent_id bigint,
            kind smallint NOT NULL,
            name text,
            voice_observed_from timestamptz
        )
    """)
    op.execute("CREATE INDEX ON discord.channel(guild_id)")
    op.execute("""
        CREATE TABLE discord.channel_sync (
            channel_id bigint PRIMARY KEY REFERENCES discord.channel
                ON DELETE CASCADE,
            since_id bigint NOT NULL,
            before_id bigint,
            state smallint NOT NULL DEFAULT 0,
            checked_at timestamptz,
            next_attempt_at timestamptz,
            failures int NOT NULL DEFAULT 0,
            last_error text,
            verified_at timestamptz,
            revisit boolean NOT NULL DEFAULT false,
            pins_due boolean NOT NULL DEFAULT true
        )
    """)
    op.execute("""
        CREATE TABLE discord.message (
            channel_id bigint REFERENCES discord.channel ON DELETE CASCADE,
            message_id bigint,
            author_id bigint NOT NULL,
            first_seen_at timestamptz NOT NULL,
            edited_at timestamptz,
            reply_to_id bigint,
            kind smallint NOT NULL,
            first_source smallint NOT NULL,
            content text,
            PRIMARY KEY (channel_id, message_id)
        )
    """)
    op.execute("""
        CREATE TABLE discord.attachment (
            channel_id bigint,
            message_id bigint,
            attachment_id bigint,
            size bigint NOT NULL,
            kind smallint NOT NULL,
            filename text NOT NULL,
            PRIMARY KEY (channel_id, message_id, attachment_id),
            FOREIGN KEY (channel_id, message_id)
                REFERENCES discord.message ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE discord.message_change (
            channel_id bigint REFERENCES discord.channel ON DELETE CASCADE,
            message_id bigint,
            revision int,
            kind smallint NOT NULL,
            source smallint NOT NULL,
            observed_at timestamptz NOT NULL,
            edited_at timestamptz,
            PRIMARY KEY (channel_id, message_id, revision)
        )
    """)
    op.execute("""
        CREATE TABLE discord.sync_gap (
            gap_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            guild_id bigint NOT NULL REFERENCES discord.guild ON DELETE CASCADE,
            channel_id bigint REFERENCES discord.channel ON DELETE CASCADE,
            from_at timestamptz NOT NULL,
            until_at timestamptz,
            reason smallint NOT NULL,
            scope smallint NOT NULL
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX ON discord.sync_gap(channel_id, scope)
        WHERE until_at IS NULL
    """)
    op.execute("""
        CREATE TABLE discord.message_pin (
            channel_id bigint,
            message_id bigint,
            pinned_at timestamptz,
            PRIMARY KEY (channel_id, message_id),
            FOREIGN KEY (channel_id, message_id)
                REFERENCES discord.message ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE discord.forum_tag (
            tag_id bigint PRIMARY KEY,
            channel_id bigint NOT NULL REFERENCES discord.channel
                ON DELETE CASCADE,
            name text NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE discord.thread_tag (
            thread_id bigint REFERENCES discord.channel ON DELETE CASCADE,
            tag_id bigint REFERENCES discord.forum_tag ON DELETE CASCADE,
            PRIMARY KEY (thread_id, tag_id)
        )
    """)


def downgrade() -> None:
    for name in (
        "thread_tag",
        "forum_tag",
        "message_pin",
        "sync_gap",
        "message_change",
        "attachment",
        "message",
        "channel_sync",
        "channel",
        "guild",
    ):
        op.execute(f"DROP TABLE discord.{name}")

    op.execute("DROP SCHEMA discord")
