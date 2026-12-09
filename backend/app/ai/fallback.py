"""Try models in order (Gemini first, then the local Ollama model) until one works."""

import logging
import time
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from typing import Any, Protocol

from app.ai.errors import ModelCallError
from app.domain.chat import ChatMessage
from app.domain.errors import DependencyUnavailableError

logger = logging.getLogger(__name__)

# After a model is unavailable (e.g. Gemini free-tier quota: 5 requests/minute, 20/day), skip it
# for this long instead of making every request wait for a call that will fail. ADR 0010.
COOLDOWN_S = 60.0


class ModelClient(Protocol):
    """One model. Raises ModelCallError when a call fails."""

    @property
    def model_name(self) -> str: ...

    async def generate_json(
        self, system: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any]
    ) -> dict[str, Any]: ...

    def stream_text(self, system: str, messages: Sequence[ChatMessage]) -> AsyncIterator[str]: ...

    async def aclose(self) -> None: ...


class FallbackLLMClient:
    """Satisfies the services' LLMClient interface. Raises DependencyUnavailableError ("llm")
    when every model fails, which the API turns into a 503.

    A model that was unavailable is skipped during its cooldown, except the last one: there is
    nothing left to fall back to, so it is always tried.
    """

    def __init__(
        self,
        clients: Sequence[ModelClient],
        cooldown_s: float = COOLDOWN_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._clients = list(clients)
        self._cooldown_s = cooldown_s
        self._clock = clock
        self._skip_until: dict[int, float] = {}

    @property
    def model_name(self) -> str:
        return " -> ".join(client.model_name for client in self._clients)

    async def generate_json(
        self, system: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any]
    ) -> dict[str, Any]:
        for index, client in self._available():
            try:
                return await client.generate_json(system, messages, schema)
            except ModelCallError as error:
                self._failed(index, client, error)
        raise DependencyUnavailableError("llm")

    async def stream_text(
        self,
        system: str,
        messages: Sequence[ChatMessage],
        on_model: Callable[[str], None] | None = None,
    ) -> AsyncIterator[str]:
        """Falls back only if a model fails before sending any text: switching models halfway
        would glue two different answers together. `on_model` hears the answering model's name
        when its first text arrives.
        """
        for index, client in self._available():
            started = False
            try:
                async for text in client.stream_text(system, messages):
                    if not started and on_model is not None:
                        on_model(client.model_name)
                    started = True
                    yield text
                return
            except ModelCallError as error:
                self._failed(index, client, error)
                if started:
                    raise DependencyUnavailableError("llm") from error
        raise DependencyUnavailableError("llm")

    async def aclose(self) -> None:
        for client in self._clients:
            await client.aclose()

    def _available(self) -> list[tuple[int, ModelClient]]:
        now = self._clock()
        last = len(self._clients) - 1
        return [
            (index, client)
            for index, client in enumerate(self._clients)
            if index == last or now >= self._skip_until.get(index, 0.0)
        ]

    def _failed(self, index: int, client: ModelClient, error: ModelCallError) -> None:
        if error.unavailable:
            self._skip_until[index] = self._clock() + self._cooldown_s
        # Details go in the message: no log formatter is configured, so `extra` alone is not shown.
        # The reason is an HTTP status or error type, never transcript text.
        skipping = f"; skipping it for {self._cooldown_s:.0f}s" if error.unavailable else ""
        logger.warning(
            "model call failed: %s (%s)%s",
            client.model_name,
            error,
            skipping,
            extra={"model": client.model_name, "reason": str(error), "cooldown": error.unavailable},
        )
