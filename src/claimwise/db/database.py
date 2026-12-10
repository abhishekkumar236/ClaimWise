from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


class Database:
    """One connection pool per process. Create it once at startup and close it at shutdown."""

    _CONNECT_TIMEOUT_SECONDS = 10
    _QUERY_TIMEOUT_SECONDS = 30

    def __init__(self, url: str) -> None:
        self._engine = create_async_engine(
            url,
            pool_pre_ping=True,  # replaces connections Postgres closed (restart, idle timeout)
            connect_args={
                "timeout": self._CONNECT_TIMEOUT_SECONDS,
                "command_timeout": self._QUERY_TIMEOUT_SECONDS,
            },
        )
        self.sessions = async_sessionmaker(self._engine, expire_on_commit=False)

    async def close(self) -> None:
        await self._engine.dispose()


SessionFactory = async_sessionmaker[AsyncSession]
