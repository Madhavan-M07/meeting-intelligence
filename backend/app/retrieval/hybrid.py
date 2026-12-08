"""Hybrid retrieval: meaning search + keyword search, merged with RRF (ADR 0004)."""

from collections.abc import Sequence
from dataclasses import replace
from typing import Protocol

from app.domain.chunk import ChunkHit, SearchFilters
from app.retrieval.fusion import reciprocal_rank_fusion

# ADR 0004: take the top 20 of each search, keep 5-8 merged chunks for the prompt.
CANDIDATES_PER_SEARCH = 20
DEFAULT_TOP_K = 6


class ChunkSearch(Protocol):
    async def nearest(
        self, vector: Sequence[float], filters: SearchFilters, limit: int
    ) -> list[ChunkHit]: ...

    async def keyword_matches(
        self, question: str, filters: SearchFilters, limit: int
    ) -> list[ChunkHit]: ...


class QueryEmbedder(Protocol):
    async def embed_query(self, text: str) -> list[float]: ...


class HybridRetriever:
    def __init__(
        self,
        chunks: ChunkSearch,
        embedder: QueryEmbedder,
        candidates_per_search: int = CANDIDATES_PER_SEARCH,
    ) -> None:
        self._chunks = chunks
        self._embedder = embedder
        self._candidates = candidates_per_search

    async def search(
        self, question: str, filters: SearchFilters | None = None, top_k: int = DEFAULT_TOP_K
    ) -> list[ChunkHit]:
        """The `top_k` chunks most relevant to `question`, best first, scored by RRF.

        The two searches run one after the other: they share one database session.
        """
        filters = filters or SearchFilters()
        vector = await self._embedder.embed_query(question)
        by_meaning = await self._chunks.nearest(vector, filters, self._candidates)
        by_keywords = await self._chunks.keyword_matches(question, filters, self._candidates)

        hits = {hit.chunk_id: hit for hit in [*by_meaning, *by_keywords]}
        fused = reciprocal_rank_fusion(
            [[hit.chunk_id for hit in by_meaning], [hit.chunk_id for hit in by_keywords]]
        )
        return [replace(hits[chunk_id], score=score) for chunk_id, score in fused[:top_k]]
