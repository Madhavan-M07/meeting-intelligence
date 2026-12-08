"""The two searches against real Postgres: pgvector cosine distance and full-text keywords."""

from datetime import date

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.chunk_repository import SqlChunkRepository
from app.db.meeting_repository import SqlMeetingRepository
from app.db.models import EMBEDDING_DIMENSION
from app.domain.chunk import Chunk, SearchFilters
from app.domain.meeting import Meeting, NewMeeting
from app.ingestion.txt_parser import parse_txt

pytestmark = pytest.mark.anyio

NO_FILTERS = SearchFilters()


def vector(hot: int) -> list[float]:
    values = [0.0] * EMBEDDING_DIMENSION
    values[hot] = 1.0
    return values


def chunk(seq: int, speaker: str, body: str) -> Chunk:
    text = f"{speaker}: {body}"
    return Chunk(seq, seq, (speaker,), float(seq), float(seq + 1), text, text)


async def meeting_with_chunks(
    session: AsyncSession, title: str, chunks: list[Chunk], vectors: list[list[float]]
) -> Meeting:
    transcript = parse_txt("[00:00:01] Priya: Hello.\n")
    meeting = await SqlMeetingRepository(session).add(
        NewMeeting(title, date(2026, 11, 30), f"{title}.txt", transcript)
    )
    await SqlChunkRepository(session).replace_for_meeting(meeting.id, chunks, vectors, "test")
    await session.commit()
    return meeting


async def test_nearest_orders_by_cosine_similarity(session: AsyncSession) -> None:
    await meeting_with_chunks(
        session,
        "Beta sync",
        [chunk(0, "Priya", "ship Friday"), chunk(1, "Bob", "QA needs time")],
        [vector(0), vector(1)],
    )

    hits = await SqlChunkRepository(session).nearest(vector(1), NO_FILTERS, limit=5)

    assert [h.text for h in hits] == ["Bob: QA needs time", "Priya: ship Friday"]
    assert hits[0].score == pytest.approx(1.0)
    assert (hits[0].meeting_title, hits[0].meeting_date) == ("Beta sync", date(2026, 11, 30))
    assert hits[0].speakers == ("Bob",)


async def test_keyword_search_matches_any_word_with_stemming(session: AsyncSession) -> None:
    await meeting_with_chunks(
        session,
        "Beta sync",
        [chunk(0, "Priya", "we ship the beta Friday"), chunk(1, "Bob", "budget review")],
        [vector(0), vector(1)],
    )

    # "shipping" is stemmed to "ship"; "say" and "when" appear in no chunk but do not block a match
    hits = await SqlChunkRepository(session).keyword_matches(
        "When did Priya say we are shipping?", NO_FILTERS, limit=5
    )

    assert [h.text for h in hits] == ["Priya: we ship the beta Friday"]


async def test_keyword_search_ranks_more_matching_words_higher(session: AsyncSession) -> None:
    await meeting_with_chunks(
        session,
        "Beta sync",
        [chunk(0, "Priya", "the beta is late"), chunk(1, "Bob", "the beta ships Friday")],
        [vector(0), vector(1)],
    )

    hits = await SqlChunkRepository(session).keyword_matches(
        "beta ship Friday", NO_FILTERS, limit=5
    )

    assert [h.text for h in hits] == ["Bob: the beta ships Friday", "Priya: the beta is late"]


async def test_keyword_search_with_only_stop_words_finds_nothing(session: AsyncSession) -> None:
    await meeting_with_chunks(session, "Beta sync", [chunk(0, "Priya", "ship")], [vector(0)])

    hits = await SqlChunkRepository(session).keyword_matches("what is it?", NO_FILTERS, limit=5)

    assert hits == []


async def test_filters_limit_by_meeting_and_speaker(session: AsyncSession) -> None:
    beta = await meeting_with_chunks(
        session,
        "Beta sync",
        [chunk(0, "Priya", "beta plan"), chunk(1, "Bob", "beta risks")],
        [vector(0), vector(0)],
    )
    await meeting_with_chunks(session, "Budget", [chunk(0, "Bob", "beta cost")], [vector(0)])
    repository = SqlChunkRepository(session)

    only_beta = SearchFilters(meeting_ids=(beta.id,))
    only_bob = SearchFilters(speakers=("Bob",))
    by_meeting = await repository.nearest(vector(0), only_beta, limit=5)
    by_speaker = await repository.keyword_matches("beta", only_bob, limit=5)

    assert sorted(h.text for h in by_meeting) == ["Bob: beta risks", "Priya: beta plan"]
    assert sorted(h.text for h in by_speaker) == ["Bob: beta cost", "Bob: beta risks"]


async def test_limit_caps_the_number_of_results(session: AsyncSession) -> None:
    await meeting_with_chunks(
        session,
        "Beta sync",
        [chunk(i, "Bob", "beta") for i in range(4)],
        [vector(i) for i in range(4)],
    )

    hits = await SqlChunkRepository(session).nearest(vector(0), NO_FILTERS, limit=2)

    assert len(hits) == 2
