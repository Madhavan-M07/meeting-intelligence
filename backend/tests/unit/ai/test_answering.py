from uuid import uuid4

import pytest

from app.ai.answering import (
    HISTORY_MESSAGES,
    answer_messages,
    cited_labels,
    label_lines,
    strip_labels,
    valid_citations,
)
from app.ai.prompts import load_prompt
from app.domain.answer import ContextLine
from app.domain.chat import ChatMessage, Role

BETA, Q1 = uuid4(), uuid4()
LINES = [
    ContextLine("S1", BETA, "Beta sync", 4, "Priya", 95.0, "We ship Friday."),
    ContextLine("S2", BETA, "Beta sync", 5, "Bob", 101.5, "QA needs two more days."),
    ContextLine("S3", Q1, "Q1 planning", 12, "Marco", 3723.0, "SSO is the top request."),
]


def test_context_has_a_heading_per_meeting_and_labelled_timed_lines() -> None:
    assert label_lines(LINES) == (
        "Meeting: Beta sync\n"
        "[S1] 00:01:35 Priya: We ship Friday.\n"
        "[S2] 00:01:41 Bob: QA needs two more days.\n"
        "\n"
        "Meeting: Q1 planning\n"
        "[S3] 01:02:03 Marco: SSO is the top request."
    )


@pytest.mark.parametrize(
    ("answer", "labels"),
    [
        ("Friday [S1].", ["S1"]),
        ("Friday [S1], but QA [S2][S1].", ["S1", "S2"]),  # in order of first use, no repeats
        ("Both [S1, S3].", ["S1", "S3"]),  # a group, though the prompt asks for [S1][S3]
        ("No labels here.", []),
        ("Not a label: [s1] [S] [Sx] S2", []),
    ],
)
def test_cited_labels(answer: str, labels: list[str]) -> None:
    assert cited_labels(answer) == labels


def test_valid_citations_point_to_real_lines() -> None:
    citations = valid_citations("Friday [S1], SSO [S3].", LINES)

    assert [(c.label, c.speaker, c.seq, c.start_s) for c in citations] == [
        ("S1", "Priya", 4, 95.0),
        ("S3", "Marco", 12, 3723.0),
    ]
    assert citations[1].meeting_title == "Q1 planning"
    assert citations[1].quote == "SSO is the top request."


def test_invented_labels_are_dropped() -> None:
    citations = valid_citations("Friday [S1], also [S9].", LINES)

    assert [c.label for c in citations] == ["S1"]


def test_strip_labels_removes_old_citations() -> None:
    assert strip_labels("We ship Friday [S1][S2]. QA agrees [S3, S4].") == (
        "We ship Friday. QA agrees."
    )


def test_answer_messages_end_with_context_and_question_after_recent_history() -> None:
    history = [ChatMessage(Role.USER, f"old {i} [S1]") for i in range(HISTORY_MESSAGES + 3)]

    messages = answer_messages("Who asked for SSO?", LINES, history)

    assert len(messages) == HISTORY_MESSAGES + 1
    assert messages[0].text == "old 3"  # oldest kept turn, label removed
    last = messages[-1]
    assert last.role is Role.USER
    assert "<transcript>\nMeeting: Beta sync" in last.text
    assert "<question>\nWho asked for SSO?\n</question>" in last.text
    assert last.text.endswith(load_prompt("answer_reminder_v1"))  # rule repeated last


def test_answer_messages_skip_empty_history_turns() -> None:
    messages = answer_messages("Q?", LINES, [ChatMessage(Role.ASSISTANT, "")])

    assert len(messages) == 1
