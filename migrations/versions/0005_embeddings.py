"""One current 768d vector per source part, plus a resumable scan."""

from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.execute("CREATE SCHEMA intelligence")
    op.execute("""
        CREATE TABLE intelligence.embedding (
            channel_id bigint NOT NULL,
            message_id bigint NOT NULL,
            attachment_id bigint,
            version bytea NOT NULL,
            profile text NOT NULL,
            embedding vector(768),
            failure text,
            UNIQUE NULLS NOT DISTINCT(channel_id,message_id,attachment_id),
            CHECK ((embedding IS NULL) <> (failure IS NULL)),
            FOREIGN KEY(channel_id,message_id)
                REFERENCES discord.message ON DELETE CASCADE,
            FOREIGN KEY(channel_id,message_id,attachment_id)
                REFERENCES discord.attachment ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE intelligence.scan (
            singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
            channel_id bigint NOT NULL,
            message_id bigint NOT NULL
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE intelligence.scan")
    op.execute("DROP TABLE intelligence.embedding")
    op.execute("DROP SCHEMA intelligence")
