"""Transcript domain model: what every parser produces, whatever the input format."""

from dataclasses import dataclass
from typing import Literal

SourceFormat = Literal["txt", "vtt"]


@dataclass(frozen=True, slots=True)
class Utterance:
    """One speaker turn.

    `seq` is the 0-based position within the meeting. Citations refer to `(meeting_id, seq)`.
    `end_s` is None only for the last utterance of a format that has no end times (.txt).
    """

    seq: int
    speaker: str
    start_s: float
    end_s: float | None
    text: str


@dataclass(frozen=True, slots=True)
class Transcript:
    """A parsed, validated transcript. Parsers guarantee at least one utterance."""

    source_format: SourceFormat
    utterances: tuple[Utterance, ...]

    @property
    def speakers(self) -> list[str]:
        """Speaker names in order of first appearance."""
        return list(dict.fromkeys(u.speaker for u in self.utterances))

    @property
    def duration_s(self) -> float:
        """Time from the meeting start to the last known timestamp."""
        return max(
            (u.end_s if u.end_s is not None else u.start_s for u in self.utterances),
            default=0.0,
        )


@dataclass(frozen=True, slots=True)
class UtterancePage:
    """Consecutive transcript lines. `next_from_seq` is None on the last page."""

    items: tuple[Utterance, ...]
    next_from_seq: int | None


def format_clock(seconds: float) -> str:
    """742.5 -> '00:12:22' (whole seconds, as shown in citations)."""
    whole = int(seconds)
    return f"{whole // 3600:02d}:{whole % 3600 // 60:02d}:{whole % 60:02d}"
