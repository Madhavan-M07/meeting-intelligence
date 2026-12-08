"""Local embeddings with fastembed (ONNX on CPU, no API key, data stays local). See ADR 0002."""

import asyncio
from collections.abc import Sequence

from fastembed import TextEmbedding


class FastEmbedEmbedder:
    """Loads the model on first use (a few seconds; downloads ~70 MB the very first time).

    Embedding is CPU work, so it runs in a worker thread to keep the event loop responsive.
    """

    def __init__(
        self,
        model_name: str,
        dimension: int,
        query_prefix: str = "",
        cache_dir: str | None = None,
    ) -> None:
        self._model_name = model_name
        self._dimension = dimension
        self._query_prefix = query_prefix
        self._cache_dir = cache_dir
        self._model: TextEmbedding | None = None
        self._loading = asyncio.Lock()

    @property
    def model_name(self) -> str:
        return self._model_name

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        model = await self._loaded_model()
        return await asyncio.to_thread(self._embed, model, list(texts))

    async def embed_query(self, text: str) -> list[float]:
        model = await self._loaded_model()
        [vector] = await asyncio.to_thread(self._embed, model, [self._query_prefix + text])
        return vector

    async def _loaded_model(self) -> TextEmbedding:
        async with self._loading:
            if self._model is None:
                self._model = await asyncio.to_thread(
                    TextEmbedding, model_name=self._model_name, cache_dir=self._cache_dir
                )
            return self._model

    def _embed(self, model: TextEmbedding, texts: list[str]) -> list[list[float]]:
        vectors = [[float(x) for x in v] for v in model.embed(texts)]
        if any(len(v) != self._dimension for v in vectors):
            raise ValueError(
                f"{self._model_name} returned vectors of the wrong size; "
                f"EMBEDDING_DIMENSION is {self._dimension}"
            )
        return vectors
