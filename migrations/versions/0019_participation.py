"""Synthetic monthly discussion participation and writing features."""

from alembic import op

revision = "0019"
down_revision = "0018"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE intelligence.participation(
            build bigint,month date,author bigint,discussion bigint,
            topic bigint NOT NULL,first_turn bigint NOT NULL,
            turns bigint NOT NULL,messages bigint NOT NULL,
            indexed bigint NOT NULL,point vector(768),
            chars bigint NOT NULL,questions bigint NOT NULL,
            exclamations bigint NOT NULL,multiline bigint NOT NULL,
            PRIMARY KEY(build,month,author,discussion),
            FOREIGN KEY(build,month) REFERENCES intelligence.personal_month
                ON DELETE CASCADE
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE intelligence.participation")
