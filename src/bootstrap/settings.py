from pydantic import Field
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


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".dev.env",
        env_nested_delimiter="__",
        extra="ignore",
    )

    pg: PgSettings = Field(default_factory=PgSettings)
    redis: RedisSettings = RedisSettings()
    rmq: RmqSettings = RmqSettings()
    minio: MinioSettings = MinioSettings()
