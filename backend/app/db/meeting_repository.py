"""Postgres storage for meetings and their utterances. Returns domain objects, never ORM rows.

Methods don't commit: the caller owns the transaction (see `get_session` in app/api/deps.py).
"""

import base64
import binascii
from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import func, insert, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import MeetingRow, UtteranceRow
from app.domain.errors import InvalidCursorError
from app.domain.meeting import Meeting, MeetingPage, MeetingStatus, NewMeeting
from app.domain.transcript import SourceFormat

_CURSOR_SEPARATOR = "|"


class SqlMeetingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, new: NewMeeting) -> Meeting:
        """Store a meeting (status `processing`) together with all its utterances."""
        transcript = new.transcript
        row = MeetingRow(
            title=new.title,
            meeting_date=new.meeting_date,
            source_filename=new.source_filename,
            source_format=transcript.source_format,
            duration_s=transcript.duration_s,
        )
        self._session.add(row)
        await self._session.flush()  # assigns id and server defaults
        await self._session.refresh(row)

        await self._session.execute(
            insert(UtteranceRow),
            [
                {
                    "meeting_id": row.id,
                    "seq": u.seq,
                    "speaker": u.speaker,
                    "start_s": u.start_s,
                    "end_s": u.end_s,
                    "text": u.text,
                }
                for u in transcript.utterances
            ],
        )
        return _to_meeting(row)

    async def get(self, meeting_id: UUID) -> Meeting | None:
        row = await self._session.get(MeetingRow, meeting_id)
        return _to_meeting(row) if row is not None else None

    async def list_page(self, limit: int, cursor: str | None = None) -> MeetingPage:
        """Newest first. Pass the returned `next_cursor` to get the following page."""
        query = select(MeetingRow).order_by(MeetingRow.created_at.desc(), MeetingRow.id.desc())
        if cursor is not None:
            created_at, meeting_id = _decode_cursor(cursor)
            query = query.where(
                tuple_(MeetingRow.created_at, MeetingRow.id) < tuple_(created_at, meeting_id)
            )
        rows = (await self._session.scalars(query.limit(limit + 1))).all()

        page, has_more = rows[:limit], len(rows) > limit
        next_cursor = _encode_cursor(page[-1]) if has_more else None
        return MeetingPage(items=tuple(_to_meeting(r) for r in page), next_cursor=next_cursor)

    async def set_status(
        self, meeting_id: UUID, status: MeetingStatus, error: str | None = None
    ) -> None:
        await self._session.execute(
            update(MeetingRow)
            .where(MeetingRow.id == meeting_id)
            .values(status=status.value, error=error, updated_at=func.now())
        )


def _to_meeting(row: MeetingRow) -> Meeting:
    return Meeting(
        id=row.id,
        title=row.title,
        meeting_date=row.meeting_date,
        source_filename=row.source_filename,
        source_format=cast(SourceFormat, row.source_format),
        status=MeetingStatus(row.status),
        error=row.error,
        duration_s=row.duration_s,
        summary=row.summary,
        topics=tuple(row.topics),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _encode_cursor(row: MeetingRow) -> str:
    raw = f"{row.created_at.isoformat()}{_CURSOR_SEPARATOR}{row.id}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode()).decode()
        created_at, meeting_id = raw.split(_CURSOR_SEPARATOR)
        return datetime.fromisoformat(created_at), UUID(meeting_id)
    except (binascii.Error, UnicodeDecodeError, ValueError) as error:
        raise InvalidCursorError("invalid pagination cursor") from error
