import asyncio

from argon2 import PasswordHasher as Argon2
from argon2.exceptions import InvalidHashError, VerificationError


class PasswordHasher:
    """Turns a password into an Argon2id hash for storage, and checks a password against that hash.

        await hash("long-enough-1") -> "$argon2id$v=19$m=65536,t=3,p=4$<random salt>$<hash>"

    The hash carries its own salt and settings, so verify() needs nothing else. Hashing is slow on purpose
    (tens of ms, 64 MiB) to make guessing expensive, so it runs in a thread: the event loop keeps serving
    other requests meanwhile (argon2-cffi releases the GIL while it works).
    """

    def __init__(self) -> None:
        self._argon2 = Argon2()  # library defaults = RFC 9106 low-memory profile: 64 MiB, 3 passes, 4 lanes

    async def hash(self, password: str) -> str:
        return await asyncio.to_thread(self._argon2.hash, password)

    async def verify(self, password_hash: str, password: str) -> bool:
        return await asyncio.to_thread(self._verify, password_hash, password)

    def _verify(self, password_hash: str, password: str) -> bool:
        try:
            return self._argon2.verify(password_hash, password)
        except (VerificationError, InvalidHashError):  # wrong password, or the stored value is not an Argon2 hash
            return False
