"""A local model served by Ollama (https://ollama.com), called over its HTTP API: the free,
offline fallback. API reference: POST /api/chat, which streams one JSON object per line.
"""

import json
from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any

import httpx2

from app.ai.errors import ModelCallError, parse_json_object
from app.domain.chat import ChatMessage

JSON_TEMPERATURE = 0.0
ANSWER_TEMPERATURE = 0.2
# Ollama's default context window is small and it silently cuts off longer prompts.
# 8192 tokens fits the system prompt, 5-8 chunks and a short chat history (ADR 0004).
CONTEXT_WINDOW_TOKENS = 8192
# Upper bound on one reply: a brief cited answer needs far less; it stops a small model that
# starts repeating the transcript, and bounds the wait on CPU.
MAX_REPLY_TOKENS = 512


class OllamaClient:
    def __init__(
        self,
        base_url: str,
        model: str,
        timeout_s: float,
        transport: httpx2.AsyncBaseTransport | None = None,  # tests pass a mock transport
    ) -> None:
        self._model = model
        self._http = httpx2.AsyncClient(base_url=base_url, timeout=timeout_s, transport=transport)

    @property
    def model_name(self) -> str:
        return self._model

    async def generate_json(
        self, system: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any]
    ) -> dict[str, Any]:
        body = self._body(system, messages, JSON_TEMPERATURE, stream=False)
        body["format"] = dict(schema)  # Ollama constrains the output to this JSON schema
        try:
            response = await self._http.post("/api/chat", json=body)
            response.raise_for_status()
            content = response.json()["message"]["content"]
        except httpx2.HTTPError as error:
            raise ModelCallError(f"ollama: {type(error).__name__}", unavailable=True) from error
        except (json.JSONDecodeError, KeyError, TypeError) as error:
            raise ModelCallError(f"ollama: {type(error).__name__}") from error
        return parse_json_object(content, "ollama")

    async def stream_text(self, system: str, messages: Sequence[ChatMessage]) -> AsyncIterator[str]:
        body = self._body(system, messages, ANSWER_TEMPERATURE, stream=True)
        try:
            async with self._http.stream("POST", "/api/chat", json=body) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if text := _text_of(line):
                        yield text
        except httpx2.HTTPError as error:
            raise ModelCallError(f"ollama: {type(error).__name__}", unavailable=True) from error
        except json.JSONDecodeError as error:
            raise ModelCallError(f"ollama: {type(error).__name__}") from error

    async def aclose(self) -> None:
        await self._http.aclose()

    def _body(
        self, system: str, messages: Sequence[ChatMessage], temperature: float, stream: bool
    ) -> dict[str, Any]:
        return {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                *({"role": m.role.value, "content": m.text} for m in messages),
            ],
            "stream": stream,
            "options": {
                "temperature": temperature,
                "num_ctx": CONTEXT_WINDOW_TOKENS,
                "num_predict": MAX_REPLY_TOKENS,
            },
        }


def _text_of(line: str) -> str:
    """The text in one streamed line; an `error` line (e.g. model not pulled) raises."""
    if not line.strip():
        return ""
    data = json.loads(line)
    if "error" in data:
        raise ModelCallError(f"ollama: {data['error']}", unavailable=True)
    return str(data.get("message", {}).get("content", ""))
