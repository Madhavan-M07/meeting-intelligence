"""Turn the speaker turns a transcription model heard into the canonical text format.

    [00:01:23] Priya: We should ship on Friday.

The model's output is never trusted as-is: speaker labels are cleaned so the transcript parser
accepts them, empty turns are dropped, and clocks that are unreadable or go backwards are
replaced by the previous turn's time (timestamps in a transcript must never go backwards).
"""

import re
from collections.abc import Sequence

from app.domain.transcript import AudioSegment, format_clock
from app.ingestion.parsing import MAX_SPEAKER_NAME_LENGTH, MAX_SPEAKER_NAME_WORDS, parse_clock

# Used when the model gives no usable label for a turn
UNKNOWN_SPEAKER = "Speaker"
# Characters that would break the `[clock] Speaker: text` line format
_LABEL_BREAKERS = re.compile(r"[:\[\]]")


def segments_to_text(segments: Sequence[AudioSegment]) -> str:
    """Canonical transcript text, one line per turn. Empty if no turn has any text."""
    lines: list[str] = []
    previous_s = 0.0
    for segment in segments:
        text = " ".join(segment.text.split())
        if not text:
            continue
        start_s = parse_clock(segment.start)
        start_s = previous_s if start_s is None else max(start_s, previous_s)
        lines.append(f"[{format_clock(start_s)}] {clean_speaker(segment.speaker)}: {text}")
        previous_s = start_s
    return "\n".join(lines)


def clean_speaker(label: str) -> str:
    """A speaker label the transcript parser accepts: no colons or brackets, at most
    4 words and 60 characters.
    """
    words = _LABEL_BREAKERS.sub(" ", label).split()[:MAX_SPEAKER_NAME_WORDS]
    name = " ".join(words)[:MAX_SPEAKER_NAME_LENGTH].strip()
    return name or UNKNOWN_SPEAKER
