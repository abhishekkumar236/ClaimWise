"""The short cache of finished answers (design 8.6): the same user sending the same question with the same options
again within ask_cache_seconds gets the stored events, with no model call and no search."""

import hashlib
import json
import logging
from typing import Any

from pydantic import BaseModel, TypeAdapter, ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)


class StoredEvent(BaseModel):
    """One event of an answer: what the stream sends, and what the cache keeps."""

    event: str
    data: dict[str, Any]  # JSON-ready: dates already written as text


_EVENTS = TypeAdapter(list[StoredEvent])


class AskCache:
    """Redis down: no cache, the error is logged, the question is answered as usual (D20)."""

    def __init__(self, redis: Redis, ttl_seconds: int) -> None:
        self._redis = redis
        self._ttl_seconds = ttl_seconds  # 0: off

    def key(self, user_id: int, request: dict[str, object]) -> str:
        """The user id is in the key, so one user's private results never reach another (8.6). The question is
        hashed, so it never sits in Redis as text: ask:7:9f86d0..."""
        digest = hashlib.sha256(json.dumps(request, sort_keys=True, default=str).encode()).hexdigest()
        return f"ask:{user_id}:{digest}"

    async def get(self, key: str) -> list[StoredEvent] | None:
        if self._ttl_seconds == 0:
            return None
        try:
            raw = await self._redis.get(key)
        except RedisError:
            logger.exception("redis unavailable: ask cache read skipped")
            return None
        if raw is None:
            return None
        try:
            return _EVENTS.validate_json(raw)  # JSON from Redis is checked like any other input
        except ValidationError:
            logger.warning("ask cache: unreadable entry ignored")
            return None

    async def put(self, key: str, events: list[StoredEvent]) -> None:
        if self._ttl_seconds == 0:
            return
        try:
            await self._redis.set(key, _EVENTS.dump_json(events), ex=self._ttl_seconds)
        except RedisError:
            logger.exception("redis unavailable: ask cache write skipped")
