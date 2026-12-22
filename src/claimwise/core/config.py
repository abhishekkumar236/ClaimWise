from enum import StrEnum
from functools import lru_cache
from typing import Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ChatProvider(StrEnum):
    """Where the chat model runs (D36). Both speak the OpenAI chat API."""

    OPENROUTER = "openrouter"  # key: OPENROUTER_API_KEY
    GEMINI = "gemini"  # Google's Gemini API; key: GEMINI_API_KEY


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

    # Questions: the gate (design 8) and the plan (design 9). Redis holds strikes, blocks and the short cache.
    redis_url: SecretStr                                                    # holds the Redis password
    chat_provider: ChatProvider = ChatProvider.GEMINI                       # who runs chat_model (D36)
    chat_model: str = "gemini-3.1-flash-lite"                               # labels and plans questions
    gemini_api_key: SecretStr | None = None                                 # needed when chat_provider is gemini
    chat_timeout_seconds: float = Field(default=20, gt=0)                   # then the fallback plan is used (D14)
    ask_embedding_timeout_seconds: float = Field(default=10, gt=0)          # per try, 1 retry; then an `error` event
    max_question_chars: int = Field(default=2000, ge=1)                     # after cleaning
    strike_limit: int = Field(default=5, ge=1)                              # refused attacks within the window ...
    strike_window_minutes: int = Field(default=10, ge=1)
    block_minutes: int = Field(default=15, ge=1)                            # ... block asking for this long
    ask_cache_seconds: int = Field(default=60, ge=0)                        # same question again: stored events; 0 = off
    query_variations_enabled: bool = True                                   # D32; each can also be switched off per request
    query_variations: int = Field(default=3, ge=0, le=5)
    query_subqueries_enabled: bool = True
    query_step_back_enabled: bool = True
    max_query_groups: int = Field(default=5, ge=1, le=10)

    # Retrieval (design 10).
    retrieval_limit: int = Field(default=10, ge=1, le=50)                   # chunks per answer, shared between groups
    retrieval_candidates: int = Field(default=30, ge=1, le=200)             # per list, before merging
    max_chunks_per_document: int = Field(default=3, ge=1)
    min_dense_score: float = Field(default=0.3, ge=0, le=1)                 # weaker meaning matches are dropped (M5, design 17)
    rrf_k: int = Field(default=60, ge=1)
    keyword_weight_for_references: float = Field(default=2.0, gt=0)         # when the question cites "Section 45" etc.
    howto_neighbours: int = Field(default=1, ge=0, le=3)                    # chunks before and after each how-to hit

    # Answers (R2, design 13).
    answer_enabled: bool = True                                             # off: R1 behaviour, clauses only
    answer_model: str = "gemini-3.1-flash-lite"                             # writes answers; an id of chat_provider (D56)
    answer_timeout_seconds: float = Field(default=30, gt=0)                 # the whole streamed call
    answer_max_tokens: int = Field(default=1000, ge=100, le=8000)           # output; reached = "cut short"
    answer_context_tokens: int = Field(default=12_000, ge=1000)             # size budget for the clauses (design 4)
    max_previous_questions: int = Field(default=3, ge=0, le=5)              # follow-ups (D60)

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

    @model_validator(mode="after")
    def _chat_key_present(self) -> Self:
        self.chat_api_key()  # a missing key stops the app at startup, not at the first question
        return self

    def chat_api_key(self) -> str:
        """The API key of chat_provider."""
        if self.chat_provider is ChatProvider.OPENROUTER:
            return self.openrouter_api_key
        if self.gemini_api_key is None:
            raise ValueError("GEMINI_API_KEY is needed when CHAT_PROVIDER is gemini")
        return self.gemini_api_key.get_secret_value()


@lru_cache
def get_settings() -> Settings:
    return Settings()
