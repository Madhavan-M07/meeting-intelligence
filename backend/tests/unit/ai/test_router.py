from typing import Any

import pytest

from app.ai.prompts import load_prompt
from app.ai.router import (
    HISTORY_MESSAGES,
    ROUTER_SCHEMA,
    QuestionRouter,
    build_router_input,
    match_speaker,
    parse_router_reply,
)
from app.domain.chat import ChatMessage, Role
from app.domain.routing import Route, RoutedQuestion
from tests.fakes import FakeLLMClient

pytestmark = pytest.mark.anyio

SPEAKERS = ["Aisha Khan", "Bob", "Marco"]
QUESTION = "What did she say about it?"


def reply(**fields: Any) -> dict[str, Any]:
    return {"route": "factual_qa", "speaker": None, "standalone_question": QUESTION} | fields


# --- parse_router_reply: the model's answer is checked, never trusted --------------------------


def test_valid_reply_is_used_as_is() -> None:
    routed = parse_router_reply(
        reply(route="speaker_specific", speaker="Bob", standalone_question="What did Bob say?"),
        QUESTION,
        SPEAKERS,
    )

    assert routed == RoutedQuestion(Route.SPEAKER_SPECIFIC, "Bob", "What did Bob say?")


@pytest.mark.parametrize("bad_route", ["weather", None, 42])
def test_unknown_route_becomes_factual_qa(bad_route: object) -> None:
    assert parse_router_reply(reply(route=bad_route), QUESTION, SPEAKERS).route is Route.FACTUAL_QA


def test_speaker_not_in_the_meetings_is_dropped() -> None:
    routed = parse_router_reply(reply(route="speaker_specific", speaker="Elon"), QUESTION, SPEAKERS)

    assert routed.speaker is None
    assert routed.route is Route.FACTUAL_QA  # nobody left to filter on


def test_speaker_on_another_route_is_kept_as_a_filter() -> None:
    routed = parse_router_reply(reply(route="action_items", speaker="marco"), QUESTION, SPEAKERS)

    assert (routed.route, routed.speaker) == (Route.ACTION_ITEMS, "Marco")


@pytest.mark.parametrize("bad_rewrite", ["", "   ", None, 7])
def test_missing_rewrite_keeps_the_original_question(bad_rewrite: object) -> None:
    routed = parse_router_reply(reply(standalone_question=bad_rewrite), QUESTION, SPEAKERS)

    assert routed.standalone_question == QUESTION


def test_empty_reply_gives_the_safe_default() -> None:
    assert parse_router_reply({}, QUESTION, SPEAKERS) == RoutedQuestion(
        Route.FACTUAL_QA, None, QUESTION
    )


# --- match_speaker ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Bob", "Bob"),
        ("  bob ", "Bob"),
        ("AISHA KHAN", "Aisha Khan"),
        ("aisha", "Aisha Khan"),  # first name of exactly one speaker
        ("Khan", None),  # surnames are not guessed
        ("Elon", None),
        ("", None),
        (None, None),
    ],
)
def test_match_speaker(name: object, expected: str | None) -> None:
    assert match_speaker(name, SPEAKERS) == expected


def test_ambiguous_first_name_matches_nobody() -> None:
    assert match_speaker("sam", ["Sam Lee", "Sam Ortiz"]) is None


# --- build_router_input -------------------------------------------------------------------------


def test_input_lists_speakers_recent_history_and_the_question() -> None:
    history = [ChatMessage(Role.USER, f"q{i}") for i in range(HISTORY_MESSAGES + 2)]

    text = build_router_input(QUESTION, history, SPEAKERS)

    assert "Known speakers: Aisha Khan, Bob, Marco" in text
    assert "user: q0" not in text and "user: q1\n" not in text  # only the most recent turns
    assert f"user: q{HISTORY_MESSAGES + 1}" in text
    assert text.endswith(f"<question>\n{QUESTION}\n</question>")


def test_input_without_history_or_speakers() -> None:
    text = build_router_input(QUESTION, [], [])

    assert "Known speakers: (unknown)" in text
    assert "<conversation>\n(none)\n</conversation>" in text


# --- QuestionRouter -----------------------------------------------------------------------------


async def test_router_sends_the_versioned_prompt_and_schema() -> None:
    llm = FakeLLMClient(json_reply=reply(route="summary"))

    routed = await QuestionRouter(llm).route(QUESTION, [], SPEAKERS)

    assert routed.route is Route.SUMMARY
    kind, system, messages = llm.calls[0]
    assert (kind, system) == ("json", load_prompt("router_v1"))
    assert len(messages) == 1 and messages[0].role is Role.USER
    assert ROUTER_SCHEMA["properties"]["route"]["enum"] == [r.value for r in Route]


async def test_without_history_the_original_question_is_kept() -> None:
    llm = FakeLLMClient(json_reply=reply(standalone_question="When are we shippingating?"))

    routed = await QuestionRouter(llm).route("When are we shipping?", [], SPEAKERS)

    assert routed.standalone_question == "When are we shipping?"


async def test_with_history_the_rewrite_is_used() -> None:
    history = [ChatMessage(Role.USER, "What did Priya say?"), ChatMessage(Role.ASSISTANT, "...")]
    llm = FakeLLMClient(json_reply=reply(standalone_question="What did Priya think of QA?"))

    routed = await QuestionRouter(llm).route("What did she think of QA?", history, SPEAKERS)

    assert routed.standalone_question == "What did Priya think of QA?"


async def test_router_falls_back_to_plain_search_when_no_model_answers() -> None:
    routed = await QuestionRouter(FakeLLMClient(fail=True)).route(QUESTION, [], SPEAKERS)

    assert routed == RoutedQuestion(Route.FACTUAL_QA, None, QUESTION)
