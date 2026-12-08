from collections.abc import Iterable, Iterator
from typing import ClassVar

import pytest

from app.ai import embedder as embedder_module
from app.ai.embedder import FastEmbedEmbedder

pytestmark = pytest.mark.anyio


class StubModel:
    """Stands in for fastembed's TextEmbedding: records inputs, returns fixed-size vectors."""

    instances: ClassVar[list["StubModel"]] = []

    def __init__(self, model_name: str, cache_dir: str | None = None, dimension: int = 3) -> None:
        self.seen: list[str] = []
        self.dimension = dimension
        StubModel.instances.append(self)

    def embed(self, texts: Iterable[str]) -> Iterator[list[float]]:
        for text in texts:
            self.seen.append(text)
            yield [float(len(text))] * self.dimension


@pytest.fixture(autouse=True)
def stub_model(monkeypatch: pytest.MonkeyPatch) -> None:
    StubModel.instances = []
    monkeypatch.setattr(embedder_module, "TextEmbedding", StubModel)


def make(dimension: int = 3) -> FastEmbedEmbedder:
    return FastEmbedEmbedder("stub-model", dimension=dimension, query_prefix="query: ")


async def test_documents_are_embedded_without_the_query_prefix() -> None:
    vectors = await make().embed_documents(["ab", "abcd"])

    assert vectors == [[2.0, 2.0, 2.0], [4.0, 4.0, 4.0]]
    assert StubModel.instances[0].seen == ["ab", "abcd"]


async def test_queries_get_the_prefix() -> None:
    await make().embed_query("who agreed?")

    assert StubModel.instances[0].seen == ["query: who agreed?"]


async def test_model_is_loaded_once_and_only_when_needed() -> None:
    embedder = make()
    assert StubModel.instances == []

    await embedder.embed_query("a")
    await embedder.embed_documents(["b"])

    assert len(StubModel.instances) == 1


async def test_no_texts_means_no_model_load() -> None:
    assert await make().embed_documents([]) == []
    assert StubModel.instances == []


async def test_wrong_vector_size_is_reported() -> None:
    with pytest.raises(ValueError, match="wrong size"):
        await make(dimension=384).embed_query("x")
