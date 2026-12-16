"""Strikes and blocks in Redis (design 8.5, D20), against the real Redis (database 15)."""

import asyncio
import logging
import time

import pytest
from redis.asyncio import Redis

from claimwise.core.redis_client import create_redis
from claimwise.modules.limits.strike_tracker import StrikeTracker

ASHA, RAVI = 1, 2


async def test_the_fifth_strike_blocks_for_the_block_time_and_others_are_not_affected(redis_client: Redis) -> None:
    tracker = StrikeTracker(redis_client, limit=5, window_seconds=600, block_seconds=900)

    assert [await tracker.add_strike(ASHA) for _ in range(4)] == [False] * 4
    assert await tracker.blocked_seconds(ASHA) == 0
    assert await tracker.add_strike(ASHA) is True

    assert 895 <= await tracker.blocked_seconds(ASHA) <= 900
    assert await tracker.blocked_seconds(RAVI) == 0


async def test_a_block_ends_by_itself(redis_client: Redis) -> None:
    tracker = StrikeTracker(redis_client, limit=1, window_seconds=600, block_seconds=1)
    assert await tracker.add_strike(ASHA) is True

    await asyncio.sleep(1.2)

    assert await tracker.blocked_seconds(ASHA) == 0


async def test_strikes_older_than_the_window_do_not_count(redis_client: Redis) -> None:
    tracker = StrikeTracker(redis_client, limit=5, window_seconds=1, block_seconds=900)
    for _ in range(4):
        await tracker.add_strike(ASHA)

    await asyncio.sleep(1.2)  # the window, started by the first strike, has ended

    assert await tracker.add_strike(ASHA) is False
    assert await tracker.blocked_seconds(ASHA) == 0


async def test_the_window_starts_at_the_first_strike_and_later_strikes_do_not_move_its_end(redis_client: Redis) -> None:
    tracker = StrikeTracker(redis_client, limit=3, window_seconds=1, block_seconds=900)
    await tracker.add_strike(ASHA)  # at 0.0 s: the window runs until 1.0 s
    await asyncio.sleep(0.6)
    await tracker.add_strike(ASHA)  # at 0.6 s: counted, but the end stays at 1.0 s
    await asyncio.sleep(0.6)

    # At 1.2 s the window has ended: this is strike 1 of a new window, not strike 3.
    assert await tracker.add_strike(ASHA) is False


async def test_strikes_at_the_same_moment_are_all_counted(redis_client: Redis) -> None:
    tracker = StrikeTracker(redis_client, limit=20, window_seconds=600, block_seconds=900)

    results = await asyncio.gather(*(tracker.add_strike(ASHA) for _ in range(20)))

    assert results.count(True) == 1  # exactly the 20th strike blocks
    assert await tracker.blocked_seconds(ASHA) > 0


async def test_with_redis_down_everything_goes_through_and_the_error_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    unreachable = create_redis("redis://127.0.0.1:1/0")  # the app's client settings; nothing listens on port 1
    tracker = StrikeTracker(unreachable, limit=1, window_seconds=600, block_seconds=900)
    started = time.perf_counter()

    with caplog.at_level(logging.ERROR):
        assert await tracker.add_strike(ASHA) is False
        assert await tracker.blocked_seconds(ASHA) == 0

    assert time.perf_counter() - started < 3  # fails fast: a question doesn't wait on a dead Redis
    assert "redis unavailable" in caplog.text
    await unreachable.aclose()
