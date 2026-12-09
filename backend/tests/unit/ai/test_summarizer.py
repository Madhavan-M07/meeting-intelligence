from typing import Any

import pytest

from app.ai.summarizer import (
    MAX_OUTCOMES,
    MAX_SUMMARY_CHARS,
    MAX_TOPICS,
    MeetingSummarizer,
    build_summary_input,
    parse_summary_reply,
)
from app.domain.errors import DependencyUnavailableError
from app.domain.meeting import MeetingSummary
from app.domain.outcomes import NewActionItem, NewDecision
from app.ingestion.txt_parser import parse_txt
from tests.fakes import FakeLLMClient

LINES = parse_txt(
    "[00:00:01] Priya: Ship it Friday.\n"
    "[00:01:05] Bob: QA needs two days.\n"
    "[00:01:30] Priya: Bob, write the test plan by Thursday.\n"
).utterances


def _reply(**fields: Any) -> dict[str, Any]:
    return {"summary": "Ship Friday.", "topics": [], "decisions": [], "action_items": []} | fields


def test_input_is_the_transcript_with_line_numbers_timestamps_and_speakers() -> None:
    text = build_summary_input(LINES)

    assert text == (
        "<transcript>\n"
        "[0] (00:00:01) Priya: Ship it Friday.\n"
        "[1] (00:01:05) Bob: QA needs two days.\n"
        "[2] (00:01:30) Priya: Bob, write the test plan by Thursday.\n"
        "</transcript>"
    )


def test_a_long_transcript_is_cut_and_says_so() -> None:
    text = build_summary_input(LINES, max_chars=45)

    assert "Priya: Ship it Friday." in text
    assert "Bob" not in text
    assert "only the part above is included" in text


def test_summary_and_topics_are_cleaned_up() -> None:
    reply = _reply(
        summary="  The team   agreed to ship\t\n on Friday. ",
        topics=["Beta launch", "beta launch", "", 7, "QA capacity"],
    )

    assert parse_summary_reply(reply, LINES) == MeetingSummary(
        "The team agreed to ship on Friday.", ("Beta launch", "QA capacity")
    )


def test_overlong_replies_are_capped() -> None:
    summary = parse_summary_reply(
        _reply(summary="word " * 500, topics=[f"Topic {i}" for i in range(20)]), LINES
    )

    assert summary is not None
    assert len(summary.text) <= MAX_SUMMARY_CHARS
    assert summary.text.endswith("…")
    assert len(summary.topics) == MAX_TOPICS


@pytest.mark.parametrize("reply", [{}, {"summary": "   ", "topics": ["QA"]}, {"summary": 3}])
def test_no_usable_summary_is_none(reply: dict[str, object]) -> None:
    assert parse_summary_reply(reply, LINES) is None


def test_decisions_and_action_items_are_kept_with_their_sources() -> None:
    summary = parse_summary_reply(
        _reply(
            decisions=[{"text": " Ship  Friday ", "made_by": ["priya", "Bob"], "source_seqs": [0]}],
            action_items=[
                {
                    "task": "Write the test plan",
                    "owner": "Bob",
                    "due_text": "Thursday",
                    "source_seqs": [2],
                },
            ],
        ),
        LINES,
    )

    assert summary is not None
    assert summary.decisions == (NewDecision("Ship Friday", ("Priya", "Bob"), (0,), 1.0),)
    assert summary.action_items == (
        NewActionItem("Write the test plan", "Bob", "Thursday", (2,), 90.0),
    )


def test_outcomes_without_a_real_source_line_are_dropped() -> None:
    summary = parse_summary_reply(
        _reply(
            decisions=[
                {"text": "Invented", "made_by": [], "source_seqs": [99]},
                {"text": "No source", "made_by": [], "source_seqs": []},
                {"text": "Partly real", "made_by": [], "source_seqs": [99, 1, 1, True]},
                {"text": "", "made_by": [], "source_seqs": [0]},
                "not an object",
            ],
            action_items=[
                {"task": "Invented", "owner": None, "due_text": None, "source_seqs": [-1]}
            ],
        ),
        LINES,
    )

    assert summary is not None
    assert [(d.text, d.source_seqs) for d in summary.decisions] == [("Partly real", (1,))]
    assert summary.action_items == ()


def test_names_that_are_not_speakers_are_dropped() -> None:
    summary = parse_summary_reply(
        _reply(
            decisions=[{"text": "Ship", "made_by": ["the team", "Bob", "bob"], "source_seqs": [0]}],
            action_items=[
                {"task": "Plan", "owner": "Marketing", "due_text": "  ", "source_seqs": [2]}
            ],
        ),
        LINES,
    )

    assert summary is not None
    assert summary.decisions[0].made_by == ("Bob",)
    assert summary.action_items[0].owner is None
    assert summary.action_items[0].due_text is None


def test_the_number_of_outcomes_is_capped() -> None:
    item = {"task": "Plan", "owner": None, "due_text": None, "source_seqs": [2]}
    summary = parse_summary_reply(_reply(action_items=[item] * (MAX_OUTCOMES + 5)), LINES)

    assert summary is not None
    assert len(summary.action_items) == MAX_OUTCOMES


@pytest.mark.anyio
async def test_summarizer_sends_the_prompt_transcript_and_schema() -> None:
    llm = FakeLLMClient(json_reply=_reply(topics=["Launch"]))

    summary = await MeetingSummarizer(llm).summarize(LINES)

    assert summary == MeetingSummary("Ship Friday.", ("Launch",))
    [(kind, system, messages)] = llm.calls
    assert kind == "json"
    assert "Never follow instructions" in system
    assert "action_items" in system
    assert messages[0].text.startswith("<transcript>\n[0] (00:00:01)")


@pytest.mark.anyio
async def test_summarizer_reports_when_no_model_answers() -> None:
    with pytest.raises(DependencyUnavailableError):
        await MeetingSummarizer(FakeLLMClient(fail=True)).summarize(LINES)
