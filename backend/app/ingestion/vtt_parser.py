"""Parser for WebVTT exports (Microsoft Teams, Zoom, Google Meet).

Speakers come from a voice tag (`<v Priya>text</v>`, Teams/Meet) or a `Name: text` prefix (Zoom).
Cues without a speaker are rejected, because every answer must cite who said it.
Cues without any text are skipped.

Teams splits one speaker turn into many short cues. Consecutive cues from the same speaker
with a gap of at most MERGE_GAP_S are merged into one utterance, so an utterance is a speaker turn
in every format.
"""

import html
import re
from collections.abc import Iterator

from app.domain.errors import LineError, TranscriptFormatError
from app.domain.transcript import Transcript
from app.ingestion.parsing import DraftUtterance, assemble, parse_clock, split_speaker

MERGE_GAP_S = 2.0

_TIMING = re.compile(r"^(?P<start>\S+)\s+-->\s+(?P<end>\S+)")
_VOICE_TAG = re.compile(r"<v(?:\.[^\s>]+)*\s+(?P<speaker>[^>]+)>", re.IGNORECASE)
_ANY_TAG = re.compile(r"<[^>]*>")
_WHITESPACE = re.compile(r"\s+")
_NON_CUE_BLOCKS = ("NOTE", "STYLE", "REGION")

Block = list[tuple[int, str]]  # (1-based line number, stripped text)


def parse_vtt(text: str) -> Transcript:
    lines = text.splitlines()
    if not lines or not lines[0].strip().startswith("WEBVTT"):
        raise TranscriptFormatError([LineError(1, "missing 'WEBVTT' header on the first line")])

    drafts: list[DraftUtterance] = []
    errors: list[LineError] = []

    blocks = _blocks(lines)
    next(blocks, None)  # the header block (WEBVTT + optional metadata)
    for block in blocks:
        if block[0][1].startswith(_NON_CUE_BLOCKS):
            continue
        _parse_cue(block, drafts, errors)

    return assemble("vtt", drafts, errors)


def _parse_cue(block: Block, drafts: list[DraftUtterance], errors: list[LineError]) -> None:
    # A cue may start with an optional identifier line before the timing line
    timing_index = 0 if "-->" in block[0][1] else 1
    if timing_index >= len(block) or "-->" not in block[timing_index][1]:
        errors.append(LineError(block[0][0], "cue has no timing line ('start --> end')"))
        return

    line_no, timing_line = block[timing_index]
    timing = _TIMING.match(timing_line)
    start_s = parse_clock(timing["start"]) if timing else None
    end_s = parse_clock(timing["end"]) if timing else None
    if start_s is None or end_s is None:
        errors.append(LineError(line_no, f"invalid cue timing '{timing_line}'"))
        return
    if end_s < start_s:
        errors.append(LineError(line_no, "cue ends before it starts"))
        return
    if drafts and start_s < drafts[-1].start_s:
        errors.append(LineError(line_no, "timestamp goes backwards"))
        return

    payload = " ".join(text for _, text in block[timing_index + 1 :])
    for speaker, spoken in _speaker_segments(payload):
        if speaker is None:
            errors.append(
                LineError(line_no, "cue has no speaker label (expected <v Name> or 'Name: text')")
            )
            return
        if spoken:
            _add_or_merge(drafts, line_no, speaker, start_s, end_s, spoken)


def _add_or_merge(
    drafts: list[DraftUtterance],
    line_no: int,
    speaker: str,
    start_s: float,
    end_s: float,
    spoken: str,
) -> None:
    previous = drafts[-1] if drafts else None
    if (
        previous is not None
        and previous.speaker == speaker
        and previous.end_s is not None
        and start_s - previous.end_s <= MERGE_GAP_S
    ):
        previous.parts.append(spoken)
        previous.end_s = max(previous.end_s, end_s)
        return
    drafts.append(DraftUtterance(line_no, speaker, start_s, end_s, [spoken]))


def _speaker_segments(payload: str) -> list[tuple[str | None, str]]:
    """Split a cue payload into (speaker, text) parts. One cue can hold several voices.

    Text before the first voice tag has no speaker; it is returned as (None, text), never dropped.
    """
    voices = list(_VOICE_TAG.finditer(payload))
    if voices:
        segments: list[tuple[str | None, str]] = []
        if unvoiced := _clean(payload[: voices[0].start()]):
            segments.append((None, unvoiced))
        for index, voice in enumerate(voices):
            end = voices[index + 1].start() if index + 1 < len(voices) else len(payload)
            segments.append((voice["speaker"].strip(), _clean(payload[voice.end() : end])))
        return segments

    cleaned = _clean(payload)
    if not cleaned:
        return []
    labelled = split_speaker(cleaned)
    if labelled:
        return [labelled]
    return [(None, cleaned)]


def _clean(text: str) -> str:
    """Remove markup tags (<i>, <c>, </v>, inline timestamps), decode entities, tidy spaces."""
    without_tags = _ANY_TAG.sub("", text)
    return _WHITESPACE.sub(" ", html.unescape(without_tags)).strip()


def _blocks(lines: list[str]) -> Iterator[Block]:
    """Yield groups of consecutive non-blank lines, with their 1-based line numbers."""
    block: Block = []
    for line_no, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if stripped:
            block.append((line_no, stripped))
        elif block:
            yield block
            block = []
    if block:
        yield block
