"""Identify publications by exact readable scope and calculation version."""

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE intelligence.analytics_build (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            guild_id bigint NOT NULL,
            channels bigint[] NOT NULL CHECK(cardinality(channels)>0),
            profile text NOT NULL,
            algorithm text NOT NULL,
            UNIQUE(guild_id,channels,profile,algorithm)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE intelligence.analytics_build")
