"""Discord voice coverage, load and synthetic member reports."""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE discord.member_count (
            guild_id bigint REFERENCES discord.guild ON DELETE CASCADE,
            day date,
            measured_at timestamptz NOT NULL,
            total integer NOT NULL CHECK(total >= 0),
            approximate boolean NOT NULL,
            PRIMARY KEY(guild_id,day)
        )
    """)
    op.execute("""
        CREATE TABLE discord.member (
            guild_id bigint REFERENCES discord.guild ON DELETE CASCADE,
            user_id bigint,
            nick text, global_name text, username text,
            PRIMARY KEY(guild_id,user_id)
        )
    """)
    op.execute("""
        CREATE TABLE discord.guild_change (
            guild_id bigint, user_id bigint, observed_at timestamptz,
            old_nick text, new_nick text,
            PRIMARY KEY(guild_id,user_id,observed_at),
            FOREIGN KEY(guild_id, user_id) REFERENCES discord.member
                ON DELETE CASCADE
        )
    """)

    for name, fields, keys in (
        ("voice_window", "named boolean NOT NULL", "channel_id"),
        ("voice_interval", "user_id bigint NOT NULL", "channel_id,user_id"),
        (
            "voice_occupancy",
            "total integer NOT NULL CHECK(total>=0)",
            "channel_id",
        ),
    ):
        op.execute(f"""
            CREATE TABLE discord.{name} (
                channel_id bigint REFERENCES discord.channel ON DELETE CASCADE,
                observed_from timestamptz NOT NULL,
                observed_until timestamptz CHECK(observed_until>=observed_from),
                {fields},
                PRIMARY KEY({keys},observed_from)
            )
        """)
        op.execute(f"""
            CREATE UNIQUE INDEX ON discord.{name}({keys})
            WHERE observed_until IS NULL
        """)


def downgrade() -> None:
    for name in (
        "voice_interval",
        "voice_occupancy",
        "voice_window",
        "guild_change",
        "member",
        "member_count",
    ):
        op.execute(f"DROP TABLE discord.{name}")
