"""Smoke test with the real embedding model (free, local; the first run downloads ~70 MB).

Opt-in: RUN_MODEL_TESTS=1 uv run pytest tests/model

Ranking quality is not asserted here. On the sample meetings, vector search alone puts the
answering chunk anywhere from #1 to #5, which is why retrieval is hybrid (ADR 0004) and why
quality is measured with the eval set (ADR 0007), not with hand-picked asserts.
"""

import math
import os

import pytest

from app.ai.embedder import FastEmbedEmbedder
from app.config import Settings

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(os.environ.get("RUN_MODEL_TESTS") != "1", reason="set RUN_MODEL_TESTS=1"),
]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


async def test_real_model_embeds_and_ranks_related_text_above_unrelated() -> None:
    settings = Settings()
    embedder = FastEmbedEmbedder(
        settings.embedding_model, settings.embedding_dimension, settings.embedding_query_prefix
    )
    related, unrelated = await embedder.embed_documents(
        [
            "Chen: I think I can have a fix for the login bug by Wednesday.",
            "Sara: The catering order for the team lunch arrives at noon.",
        ]
    )
    query = await embedder.embed_query("When will the login problem be fixed?")

    assert len(query) == settings.embedding_dimension
    assert cosine(query, related) > cosine(query, unrelated)
