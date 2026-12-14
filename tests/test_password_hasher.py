import asyncio
import time

from claimwise.core.password_hasher import PasswordHasher

hasher = PasswordHasher()


async def test_hash_is_argon2id_and_never_contains_the_password() -> None:
    password_hash = await hasher.hash("long-enough-1")

    assert password_hash.startswith("$argon2id$")
    assert "long-enough-1" not in password_hash


async def test_the_same_password_hashes_differently_each_time() -> None:
    """A new random salt per hash: two users with the same password get different hashes."""
    assert await hasher.hash("long-enough-1") != await hasher.hash("long-enough-1")


async def test_verify_accepts_only_the_right_password() -> None:
    password_hash = await hasher.hash("long-enough-1")

    assert await hasher.verify(password_hash, "long-enough-1") is True
    assert await hasher.verify(password_hash, "long-enough-2") is False
    assert await hasher.verify(password_hash, "") is False


async def test_verify_is_false_for_a_value_that_is_not_an_argon2_hash() -> None:
    assert await hasher.verify("long-enough-1", "long-enough-1") is False  # e.g. an old plain-text row


async def test_hashing_does_not_block_the_event_loop() -> None:
    """While a hash runs in its thread, other coroutines keep running."""
    ticks = 0

    async def tick() -> None:
        nonlocal ticks
        while True:
            ticks += 1
            await asyncio.sleep(0.001)

    ticker = asyncio.create_task(tick())
    started = time.perf_counter()
    await hasher.hash("long-enough-1")
    elapsed = time.perf_counter() - started
    ticker.cancel()

    assert ticks >= 3, f"event loop was blocked: {ticks} ticks during a {elapsed * 1000:.0f} ms hash"
