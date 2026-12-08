"""Google Gemini through the official `google-genai` SDK: the main model (free tier)."""

from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any

import httpx2
from google import genai
from google.genai import errors, types

from app.ai.errors import ModelCallError, parse_json_object
from app.domain.chat import ChatMessage, Role

# JSON replies (routing, extraction) should be repeatable; answers may vary a little in wording.
JSON_TEMPERATURE = 0.0
ANSWER_TEMPERATURE = 0.2
MILLISECONDS_PER_SECOND = 1000
HTTP_TOO_MANY_REQUESTS = 429
HTTP_SERVER_ERROR = 500


class GeminiClient:
    def __init__(self, api_key: str, model: str, timeout_s: float) -> None:
        self._model = model
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(timeout_s * MILLISECONDS_PER_SECOND)),
        )

    @property
    def model_name(self) -> str:
        return self._model

    async def aclose(self) -> None:
        await self._client.aio.aclose()

    async def generate_json(
        self, system: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any]
    ) -> dict[str, Any]:
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=JSON_TEMPERATURE,
            response_mime_type="application/json",
            response_json_schema=dict(schema),
        )
        try:
            response = await self._client.aio.models.generate_content(
                model=self._model, contents=_contents(messages), config=config
            )
        except (errors.APIError, httpx2.HTTPError) as error:
            raise ModelCallError(f"gemini: {_describe(error)}", _unavailable(error)) from error
        return parse_json_object(response.text, "gemini")

    async def generate_json_from_audio(
        self, system: str, audio: bytes, mime_type: str, schema: Mapping[str, Any]
    ) -> dict[str, Any]:
        """Like generate_json, with an audio file as the user's message (ADR 0011)."""
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=JSON_TEMPERATURE,
            response_mime_type="application/json",
            response_json_schema=dict(schema),
        )
        audio_part = types.Part.from_bytes(data=audio, mime_type=mime_type)
        try:
            response = await self._client.aio.models.generate_content(
                model=self._model,
                contents=[types.Content(role="user", parts=[audio_part])],
                config=config,
            )
        except (errors.APIError, httpx2.HTTPError) as error:
            raise ModelCallError(f"gemini: {_describe(error)}", _unavailable(error)) from error
        return parse_json_object(response.text, "gemini")

    async def stream_text(self, system: str, messages: Sequence[ChatMessage]) -> AsyncIterator[str]:
        config = types.GenerateContentConfig(
            system_instruction=system, temperature=ANSWER_TEMPERATURE
        )
        try:
            stream = await self._client.aio.models.generate_content_stream(
                model=self._model, contents=_contents(messages), config=config
            )
            async for chunk in stream:
                if chunk.text:
                    yield chunk.text
        except (errors.APIError, httpx2.HTTPError) as error:
            raise ModelCallError(f"gemini: {_describe(error)}", _unavailable(error)) from error


def _contents(messages: Sequence[ChatMessage]) -> list[types.Content]:
    """Gemini calls the assistant role "model"."""
    return [
        types.Content(
            role="user" if message.role is Role.USER else "model",
            parts=[types.Part(text=message.text)],
        )
        for message in messages
    ]


def _unavailable(error: Exception) -> bool:
    """Quota (429), server trouble (5xx) and network errors mean "try again later"."""
    if isinstance(error, errors.APIError):
        return error.code == HTTP_TOO_MANY_REQUESTS or error.code >= HTTP_SERVER_ERROR
    return True


def _describe(error: Exception) -> str:
    """Short reason for logs: the HTTP status (e.g. 429 = free-tier quota used up) or error type."""
    if isinstance(error, errors.APIError):
        return f"HTTP {error.code}"
    return type(error).__name__
