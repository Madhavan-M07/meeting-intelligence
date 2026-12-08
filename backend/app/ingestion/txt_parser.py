"""Parser for the canonical text format.

    [00:12:22] Priya: Let's ship the beta on Friday.
    [00:12:31] Bob: Agreed, but QA needs two more days.

Rules:
- One utterance per timestamped line. `[HH:MM:SS]`, `[MM:SS]` and fractional seconds are accepted.
- A line without a leading timestamp continues the previous utterance
  (e.g. wrapped text, "[laughs]").
- Timestamps must not go backwards.
- Every problem is collected and reported together, with line numbers.
"""

import re

from app.domain.errors import LineError
from app.domain.transcript import Transcript
from app.ingestion.parsing import DraftUtterance, assemble, parse_clock, split_speaker

# Only brackets of digits/dots/commas with at least one colon count as timestamps,
# so "[laughs]" and "[1]" are ordinary text.
_TIMESTAMPED_LINE = re.compile(r"^\[(?P<timestamp>[\d.,]*:[\d:.,]*)\]\s*(?P<rest>.*)$")


def parse_txt(text: str) -> Transcript:
    drafts: list[DraftUtterance] = []
    errors: list[LineError] = []

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue

        timestamped = _TIMESTAMPED_LINE.match(line)
        if timestamped is None:
            if drafts:
                drafts[-1].parts.append(line)
            else:
                errors.append(LineError(line_no, "text before the first timestamped line"))
            continue

        start_s = parse_clock(timestamped["timestamp"])
        if start_s is None:
            errors.append(LineError(line_no, f"invalid timestamp [{timestamped['timestamp']}]"))
            continue

        labelled = split_speaker(timestamped["rest"])
        if labelled is None:
            errors.append(LineError(line_no, "missing speaker label (expected 'Speaker: text')"))
            continue

        if drafts and start_s < drafts[-1].start_s:
            errors.append(LineError(line_no, "timestamp goes backwards"))
            continue

        speaker, spoken = labelled
        drafts.append(
            DraftUtterance(
                line=line_no,
                speaker=speaker,
                start_s=start_s,
                parts=[spoken] if spoken else [],
            )
        )

    errors.extend(LineError(d.line, "utterance has no text") for d in drafts if not d.parts)
    return assemble("txt", drafts, errors)
