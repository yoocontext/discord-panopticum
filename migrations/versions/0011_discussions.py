"""Retain the parent and evidence of each discussion link."""

from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE intelligence.turn_line
        ADD discussion bigint, ADD parent bigint, ADD reason text
    """)
    op.execute("CREATE INDEX ON intelligence.turn_line(build,discussion)")
    op.execute("""
        UPDATE intelligence.analytics_day d SET pending=true
        WHERE EXISTS (SELECT FROM intelligence.turn_line t
            WHERE (t.build,t.channel_id,t.day)=(d.build,d.channel_id,d.day))
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE intelligence.turn_line
        DROP COLUMN discussion,DROP COLUMN parent,DROP COLUMN reason
    """)
