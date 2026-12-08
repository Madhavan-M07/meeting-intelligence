from collections.abc import Sequence
from uuid import UUID, uuid4

import pytest

from app.domain.chunk import ChunkHit, SearchFilters
from app.retrieval.hybrid import HybridRetriever

pytestmark = pytest.mark.anyio

MEETING = uuid4()


def hit(name: str) -> ChunkHit:
    return ChunkHit(
        chunk_id=UUID(int=ord(name)),
        meeting_id=MEETING,
        meeting_title="Beta sync",
        meeting_date=None,
        first_seq=0,
        last_seq=1,
        speakers=("Bob",),
        start_s=0.0,
        end_s=5.0,
        text=f"chunk {name}",
        score=0.5,
    )


class StubSearch:
    """Returns fixed result lists and records what it was asked."""

    def __init__(self, by_meaning: list[ChunkHit], by_keywords: list[ChunkHit]) -> None:
        self.by_meaning = by_meaning
        self.by_keywords = by_keywords
        self.calls: list[tuple[str, SearchFilters, int]] = []

    async def nearest(
        self, vector: Sequence[float], filters: SearchFilters, limit: int
    ) -> list[ChunkHit]:
        self.calls.append(("nearest", filters, limit))
        return self.by_meaning[:limit]

    async def keyword_matches(
        self, question: str, filters: SearchFilters, limit: int
    ) -> list[ChunkHit]:
        self.calls.append(("keywords", filters, limit))
        return self.by_keywords[:limit]


class StubEmbedder:
    def __init__(self) -> None:
        self.queries: list[str] = []

    async def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return [1.0, 0.0]


async def test_chunks_found_by_both_searches_rank_first() -> None:
    search = StubSearch(by_meaning=[hit("a"), hit("b")], by_keywords=[hit("c"), hit("b")])
    retriever = HybridRetriever(search, StubEmbedder())

    results = await retriever.search("when do we ship?")

    assert [r.text for r in results] == ["chunk b", "chunk a", "chunk c"]
    assert results[0].score > results[1].score  # RRF score replaces the per-search score


async def test_returns_at_most_top_k() -> None:
    hits = [hit(name) for name in "abcdefgh"]
    retriever = HybridRetriever(StubSearch(hits, []), StubEmbedder())

    results = await retriever.search("anything", top_k=3)

    assert [r.text for r in results] == ["chunk a", "chunk b", "chunk c"]


async def test_question_is_embedded_and_filters_reach_both_searches() -> None:
    search = StubSearch([], [])
    embedder = StubEmbedder()
    filters = SearchFilters(speakers=("Bob",))

    await HybridRetriever(search, embedder, candidates_per_search=7).search("QA?", filters)

    assert embedder.queries == ["QA?"]
    assert search.calls == [("nearest", filters, 7), ("keywords", filters, 7)]


async def test_nothing_stored_gives_nothing() -> None:
    retriever = HybridRetriever(StubSearch([], []), StubEmbedder())

    assert await retriever.search("anything") == []
