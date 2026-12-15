from functools import lru_cache
from typing import Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str
    app_env: str
    openrouter_api_key: str
    qdrant_url: str
    qdrant_collection: str
    database_url: str
    embedding_model: str = "nvidia/nemotron-3.5-embed-8b:free"
    embedding_dim: int = 2048
    max_context: int = 32_000
    allowed_context: int = 30_000

    # Chunking, in characters (1500 characters is roughly 350-400 tokens).
    chunk_size: int = Field(default=1500, ge=200)
    chunk_overlap: int = Field(default=200, ge=0)

    # Ingestion worker (claimwise-worker).
    worker_cpu_percent: int = Field(default=50, ge=1, le=100)               # CPU pool size for parsing + chunking
    worker_concurrency: int = Field(default=4, ge=1)                        # documents processed at once per worker
    worker_poll_seconds: float = Field(default=2.0, gt=0)                   # wait between checks when there is no job
    embedding_batch_size: int = Field(default=16, ge=1)                     # chunks per embedding request
    embedding_concurrency: int = Field(default=2, ge=1)                     # embedding requests at once per worker
    job_max_attempts: int = Field(default=5, ge=1)
    job_lease_seconds: int = Field(default=600, ge=30)                      # a job not finished by then is taken by another worker

    # Login tokens. SecretStr keeps the key out of logs and error messages (it prints as '**********').
    jwt_secret: SecretStr = Field(min_length=32)                            # signs access tokens; anyone with it can forge one
    access_token_minutes: int = Field(default=15, ge=1, le=60)              # an access token works this long, even after logout
    refresh_token_days: int = Field(default=30, ge=1, le=90)                # stay logged in this long without using the app
    # No default on purpose: production must say `true` (cookies only over HTTPS); dev over http needs `false`.
    cookie_secure: bool

    # "Today" for business dates (a version's default effective_from), from the server's clock. An IANA name.
    business_timezone: str = "Asia/Kolkata"

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    @model_validator(mode="after")
    def _overlap_smaller_than_chunk(self) -> Self:
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return self

    @field_validator("business_timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError(f"unknown time zone {value!r}; use an IANA name such as 'Asia/Kolkata'") from error
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
