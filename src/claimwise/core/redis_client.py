from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff

_TIMEOUT_SECONDS = 0.5  # Redis on the same network answers in well under a millisecond


def create_redis(url: str) -> Redis:
    """The one way to build a Redis client here. Redis only holds strikes, blocks and a 60 s cache, and when it is down
    requests go through (D20), so a call must fail fast: redis-py's default (10 retries with growing waits) made each
    call wait about 10 s. No retry: a dropped connection costs one skipped check, which is logged, not a slow question.
    A question makes up to 3 Redis calls, so Redis down adds at most ~1.5 s."""
    return Redis.from_url(
        url,
        socket_connect_timeout=_TIMEOUT_SECONDS,
        socket_timeout=_TIMEOUT_SECONDS,
        retry=Retry(NoBackoff(), retries=0),
    )
