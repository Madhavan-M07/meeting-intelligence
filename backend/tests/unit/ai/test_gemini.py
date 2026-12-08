"""GeminiClient with the SDK's network call replaced: checks what is sent and how errors map."""

from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

import pytest
from google.genai import errors, types

from app.ai.errors import ModelCallError
from app.ai.gemini import GeminiClient
from app.domain.chat import ChatMessage, Role

pytestmark = pytest.mark.anyio

MESSAGES = [ChatMessage(Role.USER, "When?"), ChatMessage(Role.ASSISTANT, "Friday.")]
SCHEMA: dict[str, Any] = {"type": "object"}


class StubModels:
    """Stands in for `client.aio.models`; records keyword arguments of each call."""

    def __init__(self, text: str | None = None, error: Exception | None = None) -> None:
        self.text = text
        self.error = error
        self.calls: list[dict[str, Any]] = []

    async def generate_content(self, **kwargs: Any) -> SimpleNamespace:
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(text=self.text)

    async def generate_content_stream(self, **kwargs: Any) -> AsyncIterator[SimpleNamespace]:
        self.calls.append(kwargs)
        if self.error:
            raise self.error

        async def pieces() -> AsyncIterator[SimpleNamespace]:
            for text in ("We ship ", None, "Friday."):
                yield SimpleNamespace(text=text)

        return pieces()


def gemini_with(models: StubModels) -> GeminiClient:
    client = GeminiClient(api_key="test-key", model="gemini-test", timeout_s=5)
    client._client = SimpleNamespace(aio=SimpleNamespace(models=models))  # type: ignore[assignment]
    return client


async def test_json_request_uses_schema_and_maps_roles() -> None:
    models = StubModels(text='{"intent": "search"}')

    reply = await gemini_with(models).generate_json("Route it.", MESSAGES, SCHEMA)

    assert reply == {"intent": "search"}
    call = models.calls[0]
    config: types.GenerateContentConfig = call["config"]
    assert call["model"] == "gemini-test"
    assert config.system_instruction == "Route it."
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema == SCHEMA
    assert [c.role for c in call["contents"]] == ["user", "model"]


async def test_quota_error_is_a_model_error_with_the_status() -> None:
    models = StubModels(error=errors.ClientError(429, {"error": {"message": "quota"}}))

    with pytest.raises(ModelCallError, match="HTTP 429"):
        await gemini_with(models).generate_json("sys", MESSAGES, SCHEMA)


async def test_stream_skips_empty_pieces() -> None:
    stream = gemini_with(StubModels()).stream_text("sys", MESSAGES)

    assert "".join([piece async for piece in stream]) == "We ship Friday."


async def test_stream_error_is_a_model_error() -> None:
    models = StubModels(error=errors.ServerError(503, {"error": {"message": "overloaded"}}))

    with pytest.raises(ModelCallError, match="HTTP 503"):
        await collect(gemini_with(models).stream_text("sys", MESSAGES))


async def collect(stream: AsyncIterator[str]) -> str:
    return "".join([piece async for piece in stream])


async def test_audio_request_sends_the_audio_with_schema() -> None:
    models = StubModels(text='{"segments": []}')

    reply = await gemini_with(models).generate_json_from_audio(
        "Transcribe.", b"RIFF-audio", "audio/wav", SCHEMA
    )

    assert reply == {"segments": []}
    call = models.calls[0]
    config: types.GenerateContentConfig = call["config"]
    assert config.system_instruction == "Transcribe."
    assert config.response_json_schema == SCHEMA
    [content] = call["contents"]
    [part] = content.parts
    assert part.inline_data.data == b"RIFF-audio"
    assert part.inline_data.mime_type == "audio/wav"


async def test_audio_quota_error_is_a_model_error() -> None:
    models = StubModels(error=errors.ClientError(429, {"error": {"message": "quota"}}))

    with pytest.raises(ModelCallError, match="HTTP 429") as raised:
        await gemini_with(models).generate_json_from_audio("sys", b"x", "audio/mp3", SCHEMA)
    assert raised.value.unavailable
