"""POST /api/v1/chat: ask a question, get a streamed, cited answer (docs/api.md, section 5)."""

import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response, status
from fastapi.sse import EventSourceResponse, format_sse_event
from pydantic import BaseModel

from app.api.deps import get_chat_service
from app.api.errors import PROBLEM_JSON, problem_body
from app.api.schemas.chat import (
    ChatRequest,
    CitationsEvent,
    DoneEvent,
    MetaEvent,
    TokenEvent,
)
from app.domain.errors import DomainError
from app.services.chat import ChatEvent, ChatService, Citations, Done, Meta, Token

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/chat", tags=["chat"])

# Unmapped domain errors become a 500 without details (api/errors.py); reuse that body.
_INTERNAL_ERROR = problem_body(DomainError("chat stream failed"))


@router.post(
    "",
    # Not response_class=EventSourceResponse: FastAPI would expect a generator endpoint. The
    # handler returns the response itself, after all database work is done.
    response_class=Response,
    responses={
        status.HTTP_200_OK: {
            "description": "SSE stream of events: meta, token..., citations, done "
            "(or error). See docs/api.md.",
            "content": {"text/event-stream": {}},
        },
        status.HTTP_404_NOT_FOUND: {
            "description": "Unknown conversation_id",
            "content": {PROBLEM_JSON: {}},
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Invalid request",
            "content": {PROBLEM_JSON: {}},
        },
    },
)
async def ask(
    body: ChatRequest, chat: Annotated[ChatService, Depends(get_chat_service)]
) -> EventSourceResponse:
    # All database work happens here, before streaming starts; the session closes on return.
    prepared = await chat.prepare(body.question, body.conversation_id, body.meeting_ids or ())
    return EventSourceResponse(_encode(chat.answer(prepared)))


async def _encode(events: AsyncIterator[ChatEvent]) -> AsyncIterator[bytes]:
    """SSE wire format. A failure mid-stream can no longer change the HTTP status, so it is sent
    as an `error` event carrying a Problem Details body, and the stream ends.
    """
    try:
        async for event in events:
            name, payload = _payload(event)
            yield _sse(name, payload)
    except DomainError as error:
        # Expected (e.g. every model failed), but the client is the only one told: log it too.
        logger.warning("Chat stream ended with an error: %s", error)
        yield _sse("error", problem_body(error))
    except Exception:  # API boundary: log it, tell the client, never leave the stream hanging
        logger.exception("Chat stream failed")
        yield _sse("error", _INTERNAL_ERROR)


def _payload(event: ChatEvent) -> tuple[str, BaseModel]:
    match event:
        case Meta():
            return "meta", MetaEvent.from_event(event)
        case Token():
            return "token", TokenEvent(text=event.text)
        case Citations():
            return "citations", CitationsEvent.from_event(event)
        case Done():
            return "done", DoneEvent.from_event(event)


def _sse(name: str, payload: BaseModel | dict[str, Any]) -> bytes:
    data = payload.model_dump_json() if isinstance(payload, BaseModel) else json.dumps(payload)
    return format_sse_event(event=name, data_str=data)
