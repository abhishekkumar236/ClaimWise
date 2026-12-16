import logging

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)


class StrikeTracker:
    """Attack strikes and blocks per user, in Redis (design 8.5, D17).

    Every refusal for an attack is a strike. `limit` strikes within `window_seconds` of the first one block the user
    from asking for `block_seconds`. Keys expire by themselves, so nothing needs cleaning up.
    Redis down: requests go through and the error is logged (D20): better unprotected for a few minutes than no search.
    """

    def __init__(self, redis: Redis, limit: int, window_seconds: int, block_seconds: int) -> None:
        self._redis = redis
        self._limit = limit
        self._window_seconds = window_seconds
        self._block_seconds = block_seconds

    async def blocked_seconds(self, user_id: int) -> int:
        """Seconds until the user may ask again; 0 when not blocked."""
        try:
            left = await self._redis.ttl(self._blocked_key(user_id))  # -2: no key, -1: no expiry (never set here)
        except RedisError:
            logger.exception("redis unavailable: block check skipped for user %d", user_id)
            return 0
        return max(int(left), 0)

    async def add_strike(self, user_id: int) -> bool:
        """Counts one strike. True when it blocks the user."""
        strikes = self._strikes_key(user_id)
        try:
            # One round trip, run as a unit: count, and start the window only on the first strike (NX: if no expiry).
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.incr(strikes)
                pipe.expire(strikes, self._window_seconds, nx=True)
                count, _ = await pipe.execute()
            if int(count) < self._limit:
                return False
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.set(self._blocked_key(user_id), 1, ex=self._block_seconds)
                pipe.delete(strikes)  # after the block, the count starts again
                await pipe.execute()
        except RedisError:
            logger.exception("redis unavailable: strike not counted for user %d", user_id)
            return False
        logger.warning("security: user %d blocked for %d s after %d strikes", user_id, self._block_seconds, count)
        return True

    def _strikes_key(self, user_id: int) -> str:
        return f"strikes:{user_id}"

    def _blocked_key(self, user_id: int) -> str:
        return f"blocked:{user_id}"
