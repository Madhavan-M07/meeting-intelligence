"""Query router (ADR 0005, 0010): one JSON-schema LLM call that classifies the question, finds the
speaker it is about, and rewrites follow-ups into standalone questions.

The model's reply is never trusted as-is: an unknown route becomes `factual_qa`, a speaker who is
not in the meetings becomes None, and an empty rewrite keeps the original question. If no model
answers at all, the question still goes to plain search.
"""

import logging
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any, Protocol

from app.ai.prompts import load_prompt
from app.domain.chat import ChatMessage, Role
from app.domain.errors import DependencyUnavailableError
from app.domain.routing import Route, RoutedQuestion

logger = logging.getLogger(__name__)

PROMPT = "router_v1"
# The last 3 question/answer pairs are enough to resolve "she", "that", ... (docs/api.md, B2)
HISTORY_MESSAGES = 6

ROUTER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "route": {"type": "string", "enum": [route.value for route in Route]},
        "speaker": {"type": ["string", "null"]},
        "standalone_question": {"type": "string"},
    },
    "required": ["route", "speaker", "standalone_question"],
}


class JsonModel(Protocol):
    async def generate_json(
        self, system: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any]
    ) -> dict[str, Any]: ...


class QuestionRouter:
    def __init__(self, llm: JsonModel) -> None:
        self._llm = llm

    async def route(
        self, question: str, history: Sequence[ChatMessage], known_speakers: Sequence[str]
    ) -> RoutedQuestion:
        message = ChatMessage(Role.USER, build_router_input(question, history, known_speakers))
        try:
            reply = await self._llm.generate_json(load_prompt(PROMPT), [message], ROUTER_SCHEMA)
        except DependencyUnavailableError:
            logger.warning("router unavailable; using plain search")
            return RoutedQuestion(Route.FACTUAL_QA, None, question)
        routed = parse_router_reply(reply, question, known_speakers)
        if not history:
            # Nothing to resolve, and small models sometimes garble a rewrite ("shippingating").
            routed = replace(routed, standalone_question=question)
        return routed


def build_router_input(
    question: str, history: Sequence[ChatMessage], known_speakers: Sequence[str]
) -> str:
    """One user message: the speakers, the recent conversation, then the question."""
    recent = history[-HISTORY_MESSAGES:]
    conversation = "\n".join(f"{m.role.value}: {m.text}" for m in recent) or "(none)"
    speakers = ", ".join(known_speakers) or "(unknown)"
    return (
        f"Known speakers: {speakers}\n\n"
        f"<conversation>\n{conversation}\n</conversation>\n\n"
        f"<question>\n{question}\n</question>"
    )


def parse_router_reply(
    reply: Mapping[str, Any], question: str, known_speakers: Sequence[str]
) -> RoutedQuestion:
    """Turn the model's JSON into a RoutedQuestion, replacing anything invalid with a safe value."""
    value = reply.get("route")
    route = Route(value) if isinstance(value, str) and value in Route else Route.FACTUAL_QA

    speaker = match_speaker(reply.get("speaker"), known_speakers)
    if route is Route.SPEAKER_SPECIFIC and speaker is None:
        route = Route.FACTUAL_QA  # nobody to filter on

    rewritten = reply.get("standalone_question")
    standalone = rewritten.strip() if isinstance(rewritten, str) and rewritten.strip() else question
    return RoutedQuestion(route, speaker, standalone)


def match_speaker(name: object, known_speakers: Sequence[str]) -> str | None:
    """The known speaker `name` refers to: the same name ignoring case, or a first name that
    belongs to exactly one speaker ("bob" -> "Bob Lee"). None if there is no single match.
    """
    if not isinstance(name, str) or not name.strip():
        return None
    wanted = name.strip().casefold()
    for speaker in known_speakers:
        if speaker.casefold() == wanted:
            return speaker
    by_first_name = [s for s in known_speakers if s.casefold().split()[:1] == [wanted]]
    return by_first_name[0] if len(by_first_name) == 1 else None
