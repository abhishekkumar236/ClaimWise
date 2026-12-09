import asyncio
import os
from pathlib import Path
from uuid import uuid4

from claimwise.storage.storage import Storage


class LocalStorage(Storage):
    """Files in a folder on this machine: key "policies/a1b2.pdf" → <root>/policies/a1b2.pdf."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    # Disk reads and writes block. asyncio.to_thread runs them on a worker thread,
    # so other requests keep being served while a file is written.

    async def save(self, file: bytes, key: str) -> None:
        await asyncio.to_thread(self._write, self._path(key), file)

    async def get(self, key: str) -> bytes:
        return await asyncio.to_thread(self._path(key).read_bytes)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._path(key).unlink, missing_ok=True)

    async def exists(self, key: str) -> bool:
        return await asyncio.to_thread(self._path(key).is_file)

    def _path(self, key: str) -> Path:
        """The key's place on disk; refuses keys that could point outside the root folder.

        "policies/a.pdf" → <root>/policies/a.pdf;  "../.env", "/etc/passwd", "C:/x", "" → ValueError.
        """
        # Checked by its parts, not with resolve(): resolve() asks the disk, and on Windows it gave
        # wrong answers while other saves were renaming files in the same folder.
        relative = Path(key)
        if not relative.parts or relative.anchor or ".." in relative.parts:
            raise ValueError(f"Invalid storage key: {key!r}")
        return self._root / relative

    def _write(self, path: Path, file: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write to a temporary file, then swap it in with one rename: a crash mid-write
        # never leaves half a file under the real key.
        temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
        try:
            temporary.write_bytes(file)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
