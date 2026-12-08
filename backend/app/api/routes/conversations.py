"""Saved conversations (episodic memory). See docs/api.md, section 6."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import get_conversation_service
from app.api.errors import PROBLEM_JSON
from app.api.schemas.conversations import ConversationDetailResponse, ConversationListResponse
from app.services.conversations import ConversationService

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200
MAX_QUERY_LENGTH = 200

router = APIRouter(prefix="/api/v1/conversations", tags=["conversations"])

_PROBLEM: dict[str, Any] = {"content": {PROBLEM_JSON: {}}}
_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    status.HTTP_404_NOT_FOUND: {"description": "No such conversation", **_PROBLEM}
}

Service = Annotated[ConversationService, Depends(get_conversation_service)]


@router.get(
    "",
    response_model=ConversationListResponse,
    responses={status.HTTP_400_BAD_REQUEST: {"description": "Invalid cursor", **_PROBLEM}},
)
async def list_conversations(
    service: Service,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query(description="`next_cursor` from the previous page")] = None,
    q: Annotated[
        str | None, Query(max_length=MAX_QUERY_LENGTH, description="Title contains")
    ] = None,
    meeting_id: Annotated[
        UUID | None, Query(description="Only chats about this meeting (in their scope)")
    ] = None,
) -> ConversationListResponse:
    """Saved conversations, most recently active first."""
    page = await service.list_conversations(limit, cursor, q, meeting_id)
    return ConversationListResponse.from_page(page)


@router.get("/{conversation_id}", response_model=ConversationDetailResponse, responses=_NOT_FOUND)
async def get_conversation(conversation_id: UUID, service: Service) -> ConversationDetailResponse:
    """One conversation with every message and its citations, oldest first."""
    return ConversationDetailResponse.from_detail(await service.get_conversation(conversation_id))


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_NOT_FOUND)
async def delete_conversation(conversation_id: UUID, service: Service) -> Response:
    """Forget a conversation and all its messages."""
    await service.delete_conversation(conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
