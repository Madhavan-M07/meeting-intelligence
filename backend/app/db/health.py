"""Database readiness check."""

import asyncio

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.domain.errors import DependencyUnavailableError

PING_TIMEOUT_S = 2.0


class SqlDatabaseProbe:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def ping(self) -> None:
        """Run `SELECT 1`. Raises DependencyUnavailableError if the database cannot be reached."""
        try:
            async with asyncio.timeout(PING_TIMEOUT_S), self._engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except (SQLAlchemyError, OSError, TimeoutError) as error:
            raise DependencyUnavailableError("db") from error
