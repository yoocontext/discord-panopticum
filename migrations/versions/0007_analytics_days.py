"""Durable per-channel work queue."""

from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE intelligence.analytics_day (
            build bigint REFERENCES intelligence.analytics_build
                ON DELETE CASCADE,
            channel_id bigint,
            day date,
            built_at timestamptz,
            PRIMARY KEY(build,channel_id,day)
        )
    """)
    op.execute("""
        CREATE INDEX ON intelligence.analytics_day(build,day DESC,channel_id)
        WHERE built_at IS NULL
    """)


def downgrade() -> None:
    op.execute("DROP TABLE intelligence.analytics_day")
