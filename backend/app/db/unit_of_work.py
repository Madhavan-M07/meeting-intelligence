"""SqlUnitOfWork: the repositories of one transaction, for work outside a request."""

from types import TracebackType

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.chunk_repository import SqlChunkRepository
from app.db.conversation_repository import SqlConversationRepository
from app.db.meeting_repository import SqlMeetingRepository
from app.db.outcome_repository import SqlOutcomeRepository
from app.db.trace_repository import SqlTraceRepository


class SqlUnitOfWork:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._session: AsyncSession | None = None
        self._meetings: SqlMeetingRepository | None = None
        self._chunks: SqlChunkRepository | None = None
        self._conversations: SqlConversationRepository | None = None
        self._traces: SqlTraceRepository | None = None
        self._outcomes: SqlOutcomeRepository | None = None

    @property
    def meetings(self) -> SqlMeetingRepository:
        assert self._meetings is not None, "use inside `async with`"
        return self._meetings

    @property
    def chunks(self) -> SqlChunkRepository:
        assert self._chunks is not None, "use inside `async with`"
        return self._chunks

    @property
    def conversations(self) -> SqlConversationRepository:
        assert self._conversations is not None, "use inside `async with`"
        return self._conversations

    @property
    def outcomes(self) -> SqlOutcomeRepository:
        assert self._outcomes is not None, "use inside `async with`"
        return self._outcomes

    @property
    def traces(self) -> SqlTraceRepository:
        assert self._traces is not None, "use inside `async with`"
        return self._traces

    async def __aenter__(self) -> "SqlUnitOfWork":
        self._session = self._session_factory()
        self._meetings = SqlMeetingRepository(self._session)
        self._chunks = SqlChunkRepository(self._session)
        self._conversations = SqlConversationRepository(self._session)
        self._traces = SqlTraceRepository(self._session)
        self._outcomes = SqlOutcomeRepository(self._session)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        assert self._session is not None
        try:
            if exc_type is None:
                await self._session.commit()
            else:
                await self._session.rollback()
        finally:
            await self._session.close()
