"""Dependency injection: the one place that picks implementations for the service interfaces.

The engine and session factory are created in `create_app` and kept on `app.state`.
"""

from collections.abc import AsyncIterator
from typing import Annotated, cast

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.db.health import SqlDatabaseProbe
from app.services.ports import DatabaseProbe


def get_engine(request: Request) -> AsyncEngine:
    return cast(AsyncEngine, request.app.state.engine)


def get_session_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    return cast(async_sessionmaker[AsyncSession], request.app.state.session_factory)


async def get_session(
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)],
) -> AsyncIterator[AsyncSession]:
    """One transaction per request: committed if the handler succeeds, rolled back if it raises."""
    async with factory.begin() as session:
        yield session


def get_database_probe(engine: Annotated[AsyncEngine, Depends(get_engine)]) -> DatabaseProbe:
    return SqlDatabaseProbe(engine)
