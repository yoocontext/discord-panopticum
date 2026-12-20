from typing import Literal

from pydantic import (
    AliasChoices,
    Field,
    PositiveFloat,
    PositiveInt,
    SecretStr,
)
from pydantic_settings import (
    BaseSettings,
    SettingsConfigDict,
)
from sqlalchemy import URL


class PgSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".dev.env",
        env_prefix="PG__",
        extra="ignore",
    )

    host: str = "localhost"
    port: int = 5432
    db: str = "discord_panopticum"
    user: str = "discord_panopticum"
    password: str = "discord_panopticum"

    @property
    def sqlalchemy_url(self) -> URL:
        return URL.create(
            "postgresql+asyncpg",
            username=self.user,
            password=self.password,
            host=self.host,
            port=self.port,
            database=self.db,
        )


class RedisSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".dev.env",
        env_prefix="redis__",
        extra="ignore",
    )

    host: str = "localhost"
    port: int = 6379
    db: int = 0
    password: str | None = None


class RmqSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".dev.env",
        env_prefix="rmq__",
        extra="ignore",
    )

    rabbit_broker_url: str = "amqp://guest:guest@localhost:5672/"


class MinioSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".dev.env",
        env_prefix="minio__",
        extra="ignore",
    )

    endpoint_url: str = "http://localhost:9000"
    aws_access_key_id: str = "minioadmin"
    aws_secret_access_key: str = "minioadmin"


class DiscordSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".dev.env",
        env_prefix="DISCORD__",
        populate_by_name=True,
        extra="ignore",
    )

    enabled: bool = False
    token: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("DISCORD__TOKEN", "DS__BOT_TOKEN"),
    )
    retention_days: PositiveInt | None = None
    idle_seconds: PositiveFloat = 2
    check_seconds: PositiveFloat = 60
    max_retry: PositiveFloat = 300
    rate_limit_timeout: float = Field(
        default=60,
        ge=30,
    )
    message_content: bool = True
    reader_id: PositiveInt | None = None
    sources: dict[PositiveInt, frozenset[PositiveInt]] = Field(
        default_factory=dict[int, frozenset[int]],
    )


class EmbeddingSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".dev.env",
        env_prefix="EMBEDDING__",
        extra="ignore",
    )

    enabled: bool = False
    model: str = "~/models/embeddinggemma-2"
    revision: str = "embeddinggemma-2-v1"
    device: Literal["auto", "cuda", "mps", "cpu"] = "auto"
    page_size: int = Field(
        default=32,
        ge=1,
        le=128,
    )
    media_concurrency: int = Field(default=2, ge=1, le=8)
    tokens: int = Field(
        default=512,
        ge=32,
        le=2048,
    )
    frames: int = Field(
        default=4,
        ge=1,
        le=16,
    )
    max_bytes: PositiveInt = 8388608
    max_pixels: PositiveInt = 4194304
    max_seconds: PositiveInt = 30
    timeout: PositiveFloat = 15
    interval: PositiveFloat = 60
    sources: dict[PositiveInt, frozenset[PositiveInt]] = Field(
        default_factory=dict[int, frozenset[int]],
    )


class McpSettings(BaseSettings):
    edit_topics: bool = False
    model_config = SettingsConfigDict(
        env_file=".dev.env",
        env_prefix="MCP__",
        extra="ignore",
    )

    enabled: bool = False
    token: SecretStr | None = None
    port: int = Field(
        default=8765,
        ge=1024,
        le=65535,
    )
    sources: dict[PositiveInt, frozenset[PositiveInt]] = Field(
        default_factory=dict[int, frozenset[int]],
    )
    ttl: PositiveInt = 600
    capacity: PositiveInt = 256
    max_messages: int = Field(
        default=1000,
        ge=3,
        le=2000,
    )
    batch: int = Field(
        default=10,
        ge=1,
        le=10,
    )
    budget: PositiveInt = 32000


class AnalyticsSettings(BaseSettings):
    samples: int = Field(default=3, ge=1, le=10)
    excerpt_turns: int = Field(default=5, ge=1, le=30)
    turn_bytes: int = Field(default=12000, ge=256)
    synthetic_guilds: frozenset[PositiveInt] = frozenset()
    interest_similarity: float = Field(default=0.82, gt=0, le=1)
    min_author_turns: PositiveInt = 3
    direction_words: int = Field(default=3, ge=0, le=100)
    direction_similarity: float = Field(default=0.30, ge=0, le=1)
    direction_support: float = Field(default=0.16, ge=0, le=1)
    topic_similarity: float = Field(default=0.82, ge=0, le=1)
    single_similarity: float = Field(default=0.78, ge=0, le=1)
    single_contrast: float = Field(default=0.20, ge=0, le=1)
    topic_contrast: float = Field(default=0.35, ge=0, le=1)
    topic_background: int = Field(default=128, ge=2, le=2048)
    discussion_ms: int = Field(default=60000, ge=0, le=86400000)
    discussion_similarity: float = Field(default=0.72, ge=0, le=1)
    neighbors: int = Field(default=12, ge=1, le=100)
    turn_ms: int = Field(default=30000, ge=0, le=86400000)
    model_config = SettingsConfigDict(
        env_file=".dev.env",
        env_prefix="ANALYTICS__",
        extra="ignore",
    )
    enabled: bool = False
    days: int = Field(
        default=730,
        ge=1,
        le=36500,
    )
    batch: int = Field(
        default=32,
        ge=1,
        le=512,
    )
    interval: PositiveFloat = 60
    pause: PositiveFloat = 1


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".dev.env",
        env_nested_delimiter="__",
        extra="ignore",
    )

    analytics: AnalyticsSettings = Field(default_factory=AnalyticsSettings)
    mcp: McpSettings = Field(default_factory=McpSettings)
    embedding: EmbeddingSettings = Field(default_factory=EmbeddingSettings)
    discord: DiscordSettings = Field(default_factory=DiscordSettings)
    pg: PgSettings = Field(default_factory=PgSettings)
    redis: RedisSettings = RedisSettings()
    rmq: RmqSettings = RmqSettings()
    minio: MinioSettings = MinioSettings()
