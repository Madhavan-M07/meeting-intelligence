"""Meeting outcomes (ADR 0006): decisions and action items, extracted once per meeting.

Every outcome cites the transcript lines it came from; one without a valid source is never stored.
"""

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from app.domain.transcript import Utterance


class ActionItemStatus(StrEnum):
    OPEN = "open"
    DONE = "done"
    DISMISSED = "dismissed"


@dataclass(frozen=True, slots=True)
class NewDecision:
    """A decision as extracted, before it is stored. `source_seqs` is never empty."""

    text: str
    made_by: tuple[str, ...]
    source_seqs: tuple[int, ...]
    start_s: float  # start of its first source line, for ordering


@dataclass(frozen=True, slots=True)
class NewActionItem:
    task: str
    owner: str | None  # None when no owner was named
    due_text: str | None  # as said, e.g. "by Thursday"
    source_seqs: tuple[int, ...]
    start_s: float


@dataclass(frozen=True, slots=True)
class OutcomeSource:
    """A transcript line an outcome cites."""

    seq: int
    speaker: str
    start_s: float


@dataclass(frozen=True, slots=True)
class Decision:
    id: UUID
    text: str
    made_by: tuple[str, ...]
    sources: tuple[OutcomeSource, ...]


@dataclass(frozen=True, slots=True)
class ActionItem:
    id: UUID
    task: str
    owner: str | None
    due_text: str | None
    status: ActionItemStatus
    sources: tuple[OutcomeSource, ...]


@dataclass(frozen=True, slots=True)
class MeetingOutcomes:
    """A meeting's stored outcomes, in transcript order."""

    decisions: tuple[Decision, ...] = ()
    action_items: tuple[ActionItem, ...] = ()

    @property
    def open_action_item_count(self) -> int:
        return sum(item.status is ActionItemStatus.OPEN for item in self.action_items)


class OutcomeKind(StrEnum):
    DECISIONS = "decisions"
    ACTION_ITEMS = "action_items"


@dataclass(frozen=True, slots=True)
class MeetingLines:
    """Transcript lines of one meeting, in order: e.g. the lines its outcomes cite."""

    meeting_id: UUID
    meeting_title: str
    utterances: tuple[Utterance, ...]
