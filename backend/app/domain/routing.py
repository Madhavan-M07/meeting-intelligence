"""What kind of question was asked, so the right context is fetched for the answer (ADR 0005)."""

from dataclasses import dataclass
from enum import StrEnum


class Route(StrEnum):
    FACTUAL_QA = "factual_qa"  # search the transcripts (the safe default)
    SPEAKER_SPECIFIC = "speaker_specific"  # search, limited to what one person said
    SUMMARY = "summary"  # stored summary + transcript
    DECISIONS = "decisions"  # stored decisions
    ACTION_ITEMS = "action_items"  # stored action items


@dataclass(frozen=True, slots=True)
class RoutedQuestion:
    route: Route
    speaker: str | None  # always one of the meetings' real speaker names, or None
    standalone_question: str  # the question rewritten to make sense without the chat history
