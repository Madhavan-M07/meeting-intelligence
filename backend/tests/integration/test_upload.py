from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import MeetingRow, UtteranceRow
from app.main import create_app

SAMPLE = (
    Path(__file__).resolve().parents[3]
    / "data"
    / "sample-transcripts"
    / "2026-11-30-beta-launch-sync.txt"
)


@pytest.mark.anyio
async def test_uploaded_sample_is_committed_to_the_database(
    session: AsyncSession, database_url: str
) -> None:
    app = create_app(Settings(app_env="test", database_url=database_url))
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/meetings", files={"file": (SAMPLE.name, SAMPLE.read_bytes(), "text/plain")}
        )

    assert response.status_code == 202
    body = response.json()
    meeting_id = UUID(body["id"])

    # Read back through a different session: proves the upload transaction was committed
    meeting = await session.get(MeetingRow, meeting_id)
    assert meeting is not None
    assert meeting.title == "2026-11-30-beta-launch-sync"
    assert meeting.status == "processing"
    stored = await session.scalar(
        select(func.count()).select_from(UtteranceRow).where(UtteranceRow.meeting_id == meeting_id)
    )
    assert stored == body["utterance_count"] > 0
