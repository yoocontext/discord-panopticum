"""Stable direction identities, review ledger and monthly observations."""

from alembic import op

revision = "0017"
down_revision = "0016"


def upgrade() -> None:
    op.execute("""
        CREATE SEQUENCE intelligence.direction_id
    """)
    op.execute("""
        CREATE TABLE intelligence.direction_review(
            build bigint REFERENCES intelligence.analytics_build ON DELETE
                CASCADE,
            topic bigint, revision bigint NOT NULL DEFAULT 1,
            status text NOT NULL DEFAULT 'unlabelled', title text, reason text,
            PRIMARY KEY(build,topic)
        )
    """)
    op.execute("""
        INSERT INTO intelligence.direction_review(build,topic)
        SELECT DISTINCT build,direction FROM intelligence.direction_member
    """)
    op.execute("""
        SELECT setval('intelligence.direction_id',coalesce(max(direction),
            0)+1,false)
        FROM intelligence.direction_member
    """)
    op.execute("""
        ALTER TABLE intelligence.direction_member ADD FOREIGN KEY(build,
            direction)
        REFERENCES intelligence.direction_review ON DELETE CASCADE
    """)
    op.execute("""
        CREATE INDEX direction_members ON intelligence.direction_member(build,
            direction)
    """)
    op.execute("""
        CREATE TABLE intelligence.direction_decision(
            LIKE intelligence.topic_decision INCLUDING DEFAULTS INCLUDING
                INDEXES,
            FOREIGN KEY(build,topic) REFERENCES intelligence.direction_review
                ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE VIEW intelligence.direction_source AS
        SELECT g.build,g.direction AS topic,d.id
        FROM intelligence.direction_member g JOIN intelligence.discussion d
            USING(build,topic)
    """)
    op.execute("""
        CREATE TABLE intelligence.direction_month(
            build bigint,month date,direction bigint, members bigint[] NOT NULL,
            turns bigint NOT NULL,indexed bigint NOT NULL,center vector(768),
            PRIMARY KEY(build,month,direction),
            FOREIGN KEY(build,month) REFERENCES intelligence.analytics_month
                ON DELETE CASCADE,
            FOREIGN KEY(build,direction) REFERENCES
                intelligence.direction_review ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE intelligence.direction_link(
            build bigint,month date,direction bigint,previous date,parent
                bigint,
            kind text NOT NULL,distance double precision,
            PRIMARY KEY(build,month,direction,previous,parent),
            FOREIGN KEY(build,month,direction) REFERENCES
                intelligence.direction_month ON DELETE CASCADE,
            FOREIGN KEY(build,previous,parent) REFERENCES
                intelligence.direction_month ON DELETE CASCADE
        )
    """)
    op.execute("""
        ALTER TABLE intelligence.analytics_build ADD direction_revision bigint
            DEFAULT 0 NOT NULL,
            ADD direction_published_at timestamptz
    """)


def downgrade() -> None:
    op.execute("DROP TABLE intelligence.direction_link")
    op.execute("DROP TABLE intelligence.direction_month")
    op.execute("DROP VIEW intelligence.direction_source")
    op.execute("DROP TABLE intelligence.direction_decision")
    op.execute("DROP INDEX intelligence.direction_members")
    op.execute("""
        ALTER TABLE intelligence.direction_member DROP CONSTRAINT
            direction_member_build_direction_fkey
    """)
    op.execute("DROP TABLE intelligence.direction_review")
    op.execute("DROP SEQUENCE intelligence.direction_id")
    op.execute("""
        ALTER TABLE intelligence.analytics_build DROP COLUMN direction_revision,
            DROP COLUMN direction_published_at
    """)
    op.execute("UPDATE intelligence.analytics_build SET direction_version=NULL")
