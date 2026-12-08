"""Building blocks shared by all transcript parsers: timestamps, speaker labels, final assembly."""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from app.domain.errors import LineError, TranscriptFormatError
from app.domain.transcript import SourceFormat, Transcript, Utterance

MAX_UTTERANCES = 20_000
MAX_REPORTED_ERRORS = 50
MAX_SPEAKER_NAME_LENGTH = 60
# Longer "labels" are almost always sentences with a colon ("We agreed on three things: ...").
MAX_SPEAKER_NAME_WORDS = 4

# "H:MM:SS" / "HH:MM:SS", optional fraction ("." or ","): minutes and seconds 0-59
_HOURS_CLOCK = re.compile(r"^(\d{1,2}):([0-5]\d):([0-5]\d)(?:[.,](\d{1,3}))?$")
# "M:SS" / "MM:SS" / "MMM:SS" for meetings written without hours (e.g. 75:10)
_MINUTES_CLOCK = re.compile(r"^(\d{1,3}):([0-5]\d)(?:[.,](\d{1,3}))?$")

# "Speaker Name: text". The speaker is everything up to the first colon,
# unless that colon belongs to a URL ("https://...").
_SPEAKER_AND_TEXT = re.compile(
    rf"^(?P<speaker>[^:\s][^:]{{0,{MAX_SPEAKER_NAME_LENGTH - 1}}}?)\s*:(?!//)\s*(?P<text>.*)$"
)


def split_speaker(line: str) -> tuple[str, str] | None:
    """Split 'Speaker: text' into (speaker, text). None if there is no plausible speaker label."""
    match = _SPEAKER_AND_TEXT.match(line)
    if match is None:
        return None
    speaker = match["speaker"].strip()
    if len(speaker.split()) > MAX_SPEAKER_NAME_WORDS:
        return None
    return speaker, match["text"].strip()


def parse_clock(value: str) -> float | None:
    """Convert '01:02:03.5', '1:02:03', '62:03' or '62:03,500' to seconds. None if invalid."""
    value = value.strip()
    if match := _HOURS_CLOCK.match(value):
        hours, minutes, seconds, fraction = match.groups()
    elif match := _MINUTES_CLOCK.match(value):
        hours = "0"
        minutes, seconds, fraction = match.groups()
    else:
        return None
    total = float(int(hours) * 3600 + int(minutes) * 60 + int(seconds))
    if fraction:
        total += int(fraction.ljust(3, "0")) / 1000
    return total


@dataclass(slots=True)
class DraftUtterance:
    """An utterance while parsing: text may still grow from continuation lines or merged cues."""

    line: int
    speaker: str
    start_s: float
    end_s: float | None = None
    parts: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join(self.parts)


def assemble(
    source_format: SourceFormat,
    drafts: Sequence[DraftUtterance],
    errors: list[LineError],
) -> Transcript:
    """Validate the drafts as a whole and build the final Transcript, or raise with all problems.

    Missing end times are filled with the next utterance's start time.
    """
    if not drafts and not errors:
        errors.append(LineError(None, "no utterances found"))
    if len(drafts) > MAX_UTTERANCES:
        errors.append(
            LineError(None, f"too many utterances ({len(drafts)}); the limit is {MAX_UTTERANCES}")
        )
    if errors:
        raise TranscriptFormatError(_limit(sorted(errors, key=_line_order)))

    utterances = tuple(
        Utterance(
            seq=seq,
            speaker=draft.speaker,
            start_s=draft.start_s,
            end_s=draft.end_s if draft.end_s is not None else _next_start(drafts, seq),
            text=draft.text,
        )
        for seq, draft in enumerate(drafts)
    )
    return Transcript(source_format=source_format, utterances=utterances)


def _next_start(drafts: Sequence[DraftUtterance], seq: int) -> float | None:
    return drafts[seq + 1].start_s if seq + 1 < len(drafts) else None


def _line_order(error: LineError) -> tuple[bool, int]:
    # File-level errors (line=None) first, then by line number
    return (error.line is not None, error.line or 0)


def _limit(errors: list[LineError]) -> list[LineError]:
    if len(errors) <= MAX_REPORTED_ERRORS:
        return errors
    hidden = len(errors) - MAX_REPORTED_ERRORS
    return [*errors[:MAX_REPORTED_ERRORS], LineError(None, f"...and {hidden} more problems")]
