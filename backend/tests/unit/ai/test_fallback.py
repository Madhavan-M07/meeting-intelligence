from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any

import pytest

from app.ai.errors import ModelCallError
from app.ai.fallback import FallbackLLMClient
from app.domain.chat import ChatMessage, Role
from app.domain.errors import DependencyUnavailableError

pytestmark = pytest.mark.anyio

QUESTION = [ChatMessage(Role.USER, "When do we ship?")]
SCHEMA: dict[str, Any] = {"type": "object"}


class StubModel:
    """One model that either works, fails at once, or fails after sending some text."""

    def __init__(
        self,
        name: str,
        works: bool = True,
        pieces_before_failing: int = 0,
        unavailable: bool = True,
    ) -> None:
        self.unavailable = unavailable
        self.closed = False
        self.name = name
        self.works = works
        self.pieces_before_failing = pieces_before_failing
        self.calls = 0

    @property
    def model_name(self) -> str:
        return self.name

    async def generate_json(
        self, system: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any]
    ) -> dict[str, Any]:
        self.calls += 1
        if not self.works:
            raise ModelCallError(f"{self.name}: HTTP 429", self.unavailable)
        return {"from": self.name}

    async def stream_text(self, system: str, messages: Sequence[ChatMessage]) -> AsyncIterator[str]:
        self.calls += 1
        for i in range(self.pieces_before_failing):
            yield f"{self.name}-{i} "
        if not self.works:
            raise ModelCallError(f"{self.name}: HTTP 429", self.unavailable)
        yield f"{self.name} answer"

    async def aclose(self) -> None:
        self.closed = True


async def collect(stream: AsyncIterator[str]) -> str:
    return "".join([piece async for piece in stream])


async def test_json_uses_the_first_model_when_it_works() -> None:
    first, second = StubModel("gemini"), StubModel("ollama")

    reply = await FallbackLLMClient([first, second]).generate_json("sys", QUESTION, SCHEMA)

    assert reply == {"from": "gemini"}
    assert second.calls == 0


async def test_json_falls_back_when_the_first_model_fails(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = FallbackLLMClient([StubModel("gemini", works=False), StubModel("ollama")])

    reply = await client.generate_json("sys", QUESTION, SCHEMA)

    assert reply == {"from": "ollama"}
    assert "model call failed: gemini (gemini: HTTP 429); skipping it for 60s" in caplog.text


async def test_a_bad_reply_is_logged_without_a_skip(caplog: pytest.LogCaptureFixture) -> None:
    bad = StubModel("gemini", works=False, unavailable=False)

    await FallbackLLMClient([bad, StubModel("ollama")]).generate_json("sys", QUESTION, SCHEMA)

    assert "model call failed: gemini (gemini: HTTP 429)" in caplog.text
    assert "skipping" not in caplog.text


async def test_json_raises_unavailable_when_every_model_fails() -> None:
    client = FallbackLLMClient([StubModel("gemini", works=False), StubModel("ollama", False)])

    with pytest.raises(DependencyUnavailableError):
        await client.generate_json("sys", QUESTION, SCHEMA)


async def test_stream_falls_back_when_the_first_model_fails_before_any_text() -> None:
    client = FallbackLLMClient([StubModel("gemini", works=False), StubModel("ollama")])

    assert await collect(client.stream_text("sys", QUESTION)) == "ollama answer"


async def test_stream_does_not_switch_models_halfway_through_an_answer() -> None:
    second = StubModel("ollama")
    client = FallbackLLMClient([StubModel("gemini", works=False, pieces_before_failing=1), second])

    with pytest.raises(DependencyUnavailableError):
        await collect(client.stream_text("sys", QUESTION))
    assert second.calls == 0


async def test_stream_raises_unavailable_when_every_model_fails() -> None:
    client = FallbackLLMClient([StubModel("gemini", works=False)])

    with pytest.raises(DependencyUnavailableError):
        await collect(client.stream_text("sys", QUESTION))


async def test_model_name_lists_the_chain() -> None:
    client = FallbackLLMClient([StubModel("gemini"), StubModel("ollama")])

    assert client.model_name == "gemini -> ollama"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


async def test_an_unavailable_model_is_skipped_during_its_cooldown() -> None:
    clock = Clock()
    gemini, ollama = StubModel("gemini", works=False), StubModel("ollama")
    client = FallbackLLMClient([gemini, ollama], cooldown_s=60, clock=clock)

    await client.generate_json("sys", QUESTION, SCHEMA)  # gemini fails -> cooldown starts
    await client.generate_json("sys", QUESTION, SCHEMA)
    assert gemini.calls == 1  # skipped the second time

    clock.now += 61
    await client.generate_json("sys", QUESTION, SCHEMA)
    assert gemini.calls == 2  # tried again after the cooldown


async def test_a_bad_reply_does_not_start_a_cooldown() -> None:
    gemini = StubModel("gemini", works=False, unavailable=False)
    client = FallbackLLMClient([gemini, StubModel("ollama")], clock=Clock())

    await client.generate_json("sys", QUESTION, SCHEMA)
    await client.generate_json("sys", QUESTION, SCHEMA)

    assert gemini.calls == 2


async def test_the_last_model_is_always_tried_even_in_cooldown() -> None:
    only = StubModel("ollama", works=False)
    client = FallbackLLMClient([only], clock=Clock())

    for _ in range(2):
        with pytest.raises(DependencyUnavailableError):
            await client.generate_json("sys", QUESTION, SCHEMA)
    assert only.calls == 2


async def test_aclose_closes_every_model() -> None:
    models = [StubModel("gemini"), StubModel("ollama")]

    await FallbackLLMClient(models).aclose()

    assert all(model.closed for model in models)
