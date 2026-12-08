"""Reciprocal Rank Fusion: merge several best-first result lists into one (ADR 0004)."""

from collections.abc import Hashable, Sequence

# Standard value from the original RRF paper (Cormack et al., 2009). ADR 0004.
RRF_K = 60


def reciprocal_rank_fusion[Key: Hashable](
    rankings: Sequence[Sequence[Key]], k: int = RRF_K
) -> list[tuple[Key, float]]:
    """Score each item by the sum of 1 / (k + rank) over the lists it appears in (rank from 1).

    Uses only positions, never raw scores, so lists with different score scales (cosine
    similarity, keyword rank) can be merged without normalising. Returns (item, score) pairs,
    best first; ties keep the order in which the items were first seen.
    """
    scores: dict[Key, float] = {}
    for ranking in rankings:
        for rank, key in enumerate(ranking, start=1):
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: item[1], reverse=True)
