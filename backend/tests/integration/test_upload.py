from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import ChunkRow, MeetingRow, UtteranceRow
from app.main import create_app
from tests.fakes import FakeEmbedder

pytestmark = pytest.mark.anyio

SAMPLE = (
    Path(__file__).resolve().parents[3]
    / "data"
    / "sample-transcripts"
    / "2026-11-30-beta-launch-sync.txt"
)


def upload_sample(database_url: str, embedder: FakeEmbedder) -> UUID:
    app = create_app(Settings(app_env="test", database_url=database_url), embedder)
    # TestClient runs background tasks before returning, like the server does after responding
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/meetings", files={"file": (SAMPLE.name, SAMPLE.read_bytes(), "text/plain")}
        )
    assert response.status_code == 202
    return UUID(response.json()["id"])


async def count(
    session: AsyncSession, table: type[ChunkRow] | type[UtteranceRow], meeting_id: UUID
) -> int:
    result = await session.scalar(
        select(func.count()).select_from(table).where(table.meeting_id == meeting_id)
    )
    return result or 0


async def test_upload_is_stored_then_indexed_in_the_background(
    session: AsyncSession, database_url: str
) -> None:
    meeting_id = upload_sample(database_url, FakeEmbedder())

    meeting = await session.get(MeetingRow, meeting_id)
    assert meeting is not None
    assert meeting.title == "2026-11-30-beta-launch-sync"
    assert meeting.status == "ready"
    assert meeting.error is None
    assert await count(session, UtteranceRow, meeting_id) == 34
    assert await count(session, ChunkRow, meeting_id) == 5
    models = (await session.scalars(select(ChunkRow.embedding_model).distinct())).all()
    assert models == ["fake-embedder"]


async def test_failed_indexing_marks_meeting_failed_and_stores_no_chunks(
    session: AsyncSession, database_url: str
) -> None:
    meeting_id = upload_sample(database_url, FakeEmbedder(fail=True))

    meeting = await session.get(MeetingRow, meeting_id)
    assert meeting is not None
    assert meeting.status == "failed"
    assert meeting.error == "Processing failed (RuntimeError)"
    assert await count(session, ChunkRow, meeting_id) == 0
    assert await count(session, UtteranceRow, meeting_id) == 34  # the upload itself is kept
