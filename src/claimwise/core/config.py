from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str
    app_env: str
    openrouter_api_key: str
    qdrant_url: str
    qdrant_collection: str
    embedding_model: str = "nvidia/nemotron-3.5-embed-8b:free"
    embedding_dim: int = 2048
    max_context: int = 32_000
    allowed_context: int = 30_000
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
