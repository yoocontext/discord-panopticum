"""Second-level memberships for the current topic catalogue."""

from alembic import op

revision = "0016"
down_revision = "0015"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE intelligence.analytics_build ADD direction_version text
    """)
    op.execute("""
        CREATE TABLE intelligence.direction_member(
            build bigint,topic bigint,direction bigint NOT NULL,
            PRIMARY KEY(build,topic),
            FOREIGN KEY(build,topic) REFERENCES intelligence.topic_review
                ON DELETE CASCADE
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE intelligence.direction_member")
    op.execute("""
        ALTER TABLE intelligence.analytics_build DROP COLUMN direction_version
    """)
