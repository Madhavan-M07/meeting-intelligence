"""OllamaClient against a mock HTTP transport: no Ollama server needed."""

import json
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx2
import pytest

from app.ai.errors import ModelCallError
from app.ai.ollama import CONTEXT_WINDOW_TOKENS, MAX_REPLY_TOKENS, OllamaClient
from app.domain.chat import ChatMessage, Role

pytestmark = pytest.mark.anyio

MESSAGES = [
    ChatMessage(Role.USER, "When do we ship?"),
    ChatMessage(Role.ASSISTANT, "Friday."),
    ChatMessage(Role.USER, "Who said so?"),
]
SCHEMA: dict[str, Any] = {"type": "object", "properties": {"intent": {"type": "string"}}}


def client_replying(
    handler: Callable[[httpx2.Request], httpx2.Response], sent: list[dict[str, Any]]
) -> OllamaClient:
    def record(request: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(request.content))
        return handler(request)

    return OllamaClient("http://ollama", "qwen2.5:3b", 5, transport=httpx2.MockTransport(record))


def chat_reply(content: str) -> httpx2.Response:
    return httpx2.Response(200, json={"message": {"role": "assistant", "content": content}})


def streamed(*lines: dict[str, Any]) -> httpx2.Response:
    return httpx2.Response(200, text="\n".join(json.dumps(line) for line in lines) + "\n")


async def collect(stream: AsyncIterator[str]) -> str:
    return "".join([piece async for piece in stream])


async def test_json_request_carries_system_history_schema_and_context_size() -> None:
    sent: list[dict[str, Any]] = []
    client = client_replying(lambda _: chat_reply('{"intent": "search"}'), sent)

    reply = await client.generate_json("Route the question.", MESSAGES, SCHEMA)

    assert reply == {"intent": "search"}
    body = sent[0]
    assert body["model"] == "qwen2.5:3b"
    assert body["stream"] is False
    assert body["format"] == SCHEMA
    assert body["options"]["num_ctx"] == CONTEXT_WINDOW_TOKENS
    assert body["options"]["num_predict"] == MAX_REPLY_TOKENS
    assert [m["role"] for m in body["messages"]] == ["system", "user", "assistant", "user"]
    assert body["messages"][0]["content"] == "Route the question."


async def test_json_reply_that_is_not_json_is_a_model_error() -> None:
    client = client_replying(lambda _: chat_reply("Sure! Here you go"), [])

    with pytest.raises(ModelCallError, match="not valid JSON"):
        await client.generate_json("sys", MESSAGES, SCHEMA)


async def test_http_error_is_a_model_error() -> None:
    client = client_replying(lambda _: httpx2.Response(500, json={"error": "boom"}), [])

    with pytest.raises(ModelCallError):
        await client.generate_json("sys", MESSAGES, SCHEMA)


async def test_server_not_running_is_a_model_error() -> None:
    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("connection refused", request=request)

    client = client_replying(refuse, [])

    with pytest.raises(ModelCallError, match="ConnectError"):
        await client.generate_json("sys", MESSAGES, SCHEMA)


async def test_stream_yields_text_pieces_in_order() -> None:
    sent: list[dict[str, Any]] = []
    reply = streamed(
        {"message": {"content": "We ship "}, "done": False},
        {"message": {"content": "Friday."}, "done": False},
        {"message": {"content": ""}, "done": True},
    )
    client = client_replying(lambda _: reply, sent)

    assert await collect(client.stream_text("sys", MESSAGES)) == "We ship Friday."
    assert sent[0]["stream"] is True
    assert "format" not in sent[0]


async def test_stream_error_line_is_a_model_error() -> None:
    client = client_replying(lambda _: streamed({"error": "model 'x' not found"}), [])

    with pytest.raises(ModelCallError, match="not found"):
        await collect(client.stream_text("sys", MESSAGES))
