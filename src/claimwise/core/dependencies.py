from typing import Annotated

from fastapi import Depends, Request
from redis.asyncio import Redis

from claimwise.core.password_hasher import PasswordHasher


def get_password_hasher() -> PasswordHasher:
    return PasswordHasher()


# Used by users (hash at registration) and auth (verify at login).
PasswordHasherDep = Annotated[PasswordHasher, Depends(get_password_hasher)]


def get_redis(request: Request) -> Redis:
    redis: Redis = request.app.state.redis  # created once in create_app()
    return redis


# Used by limits (strikes, blocks) and retrieval (the ask cache).
RedisDep = Annotated[Redis, Depends(get_redis)]
