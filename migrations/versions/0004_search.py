"""Transactional full-text and visible reply lookup."""

from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.execute("""
        CREATE INDEX message_words ON discord.message
        USING gin(to_tsvector('russian',content))
    """)
    op.execute("""
        CREATE INDEX filename_words ON discord.attachment
        USING gin(to_tsvector('russian',filename))
    """)
    op.execute("""
        CREATE INDEX message_replies ON discord.message
        (channel_id,reply_to_id,message_id)
        WHERE reply_to_id IS NOT NULL AND content IS NOT NULL
    """)


def downgrade() -> None:
    op.execute("DROP INDEX discord.message_replies")
    op.execute("DROP INDEX discord.filename_words")
    op.execute("DROP INDEX discord.message_words")
