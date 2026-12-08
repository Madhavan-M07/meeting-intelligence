"""Building the answer prompt and checking its citations (docs/api.md, B3). Pure functions."""

import re
from collections.abc import Sequence

from app.ai.prompts import load_prompt
from app.domain.answer import Citation, ContextLine
from app.domain.chat import ChatMessage, Role
from app.domain.transcript import format_clock

ANSWER_PROMPT = "answer_v1"
# Repeated after the question: small local models follow a rule there far more reliably than at
# the top of a long prompt (qwen2.5:3b cited 3 of 3 test answers with it, 0 of 3 without).
ANSWER_REMINDER = "answer_reminder_v1"
# Earlier turns give follow-ups their meaning; 3 question/answer pairs are enough (as for routing).
HISTORY_MESSAGES = 6
NOT_COVERED_ANSWER = "The meetings I can see don't cover this."

# One label, as the model is told to write it: [S3]. Also accepts [S3, S5] written as a group.
_LABEL_GROUP = re.compile(r"\[(S\d+(?:\s*,\s*S\d+)*)\]")
_LABEL = re.compile(r"S\d+")


def label_lines(lines: Sequence[ContextLine]) -> str:
    """The context block: a meeting heading, then one labelled line per utterance."""
    blocks: list[str] = []
    current_meeting = None
    for line in lines:
        if line.meeting_id != current_meeting:
            current_meeting = line.meeting_id
            blocks.append(f"\nMeeting: {line.meeting_title}")
        blocks.append(f"[{line.label}] {format_clock(line.start_s)} {line.speaker}: {line.text}")
    return "\n".join(blocks).strip()


def answer_messages(
    question: str, lines: Sequence[ContextLine], history: Sequence[ChatMessage]
) -> list[ChatMessage]:
    """Recent history (without its old citation labels), then the context and the question."""
    recent = [
        ChatMessage(m.role, strip_labels(m.text)) for m in history[-HISTORY_MESSAGES:] if m.text
    ]
    current = (
        f"<transcript>\n{label_lines(lines)}\n</transcript>\n\n"
        f"<question>\n{question}\n</question>\n\n{load_prompt(ANSWER_REMINDER)}"
    )
    return [*recent, ChatMessage(Role.USER, current)]


def strip_labels(text: str) -> str:
    """Remove [Sn] labels: in earlier answers they point to lines the model no longer sees."""
    return re.sub(r"\s*" + _LABEL_GROUP.pattern, "", text)


def cited_labels(answer: str) -> list[str]:
    """Every label in the answer, in order of first use, without repeats."""
    seen: dict[str, None] = {}
    for group in _LABEL_GROUP.findall(answer):
        for label in _LABEL.findall(group):
            seen.setdefault(label, None)
    return list(seen)


def valid_citations(answer: str, lines: Sequence[ContextLine]) -> list[Citation]:
    """Citations for the labels that match a line the model was given. Invented labels are
    dropped (guardrail): a citation must always lead to a real transcript line.
    """
    by_label = {line.label: line for line in lines}
    return [
        Citation(
            label=line.label,
            meeting_id=line.meeting_id,
            meeting_title=line.meeting_title,
            seq=line.seq,
            speaker=line.speaker,
            start_s=line.start_s,
            quote=line.text,
        )
        for label in cited_labels(answer)
        if (line := by_label.get(label)) is not None
    ]
