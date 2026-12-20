"""Monthly synthetic author profiles and disjoint interest counts."""

from alembic import op

revision = "0018"
down_revision = "0017"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE intelligence.personal_month(
            build bigint,month date,version text NOT NULL,
            PRIMARY KEY(build,month),
            FOREIGN KEY(build,month) REFERENCES intelligence.analytics_month
                ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE intelligence.author_month(
            build bigint,month date,author bigint,texts bigint NOT NULL,
            indexed bigint NOT NULL,point vector(768),
            PRIMARY KEY(build,month,author),
            FOREIGN KEY(build,month) REFERENCES intelligence.personal_month ON
                DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE intelligence.interest_month(
            build bigint,month date,author bigint,interest bigint,
            turns bigint NOT NULL,anchor vector(768),center vector(768),
            PRIMARY KEY(build,author,month,interest),
            FOREIGN KEY(build,month) REFERENCES intelligence.personal_month ON
                DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE INDEX ON intelligence.interest_month(build,month)
    """)
    op.execute("""
        CREATE TABLE intelligence.author_topic(
            build bigint,month date,author bigint,interest bigint,topic bigint,
            turns bigint NOT NULL,PRIMARY KEY(build,month,author,interest,
                topic),
            FOREIGN KEY(build,month) REFERENCES intelligence.personal_month ON
                DELETE CASCADE
        )
    """)
    # later months depend on the earliest surviving author anchors
    op.execute("""
        CREATE FUNCTION intelligence.invalidate_personal() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            DELETE FROM intelligence.personal_month
            WHERE build=OLD.build AND month>=OLD.month;
            RETURN NULL;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER invalidate_personal AFTER UPDATE OF published_at
        ON intelligence.analytics_month FOR EACH ROW
        WHEN (OLD.published_at IS NOT NULL AND NEW.published_at IS NULL)
        EXECUTE FUNCTION intelligence.invalidate_personal()
    """)


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER invalidate_personal ON intelligence.analytics_month"
    )
    op.execute("DROP FUNCTION intelligence.invalidate_personal()")
    op.execute("DROP TABLE intelligence.author_topic")
    op.execute("DROP TABLE intelligence.interest_month")
    op.execute("DROP TABLE intelligence.author_month")
    op.execute("DROP TABLE intelligence.personal_month")
