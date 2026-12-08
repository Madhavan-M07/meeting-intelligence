"""Speaker-turn window chunking (ADR 0001). Pure functions: no I/O, no model.

Whole utterances are grouped in order until the next one would push the window past
`max_tokens`. Consecutive windows share one utterance, so a question at the end of one window
is also next to its answer at the start of the next. An utterance is never split: one that is
longer than the limit becomes a window of its own.
"""

import math
from collections.abc import Sequence
from datetime import date

from app.domain.chunk import Chunk
from app.domain.transcript import Utterance, format_clock

# ADR 0001: ~150 tokens is about one minute of talk, one question-answer exchange.
MAX_CHUNK_TOKENS = 150
# ADR 0001: one shared utterance between consecutive windows.
OVERLAP_UTTERANCES = 1
# English averages ~1.3 tokens per word for the bge (WordPiece) tokenizer. An estimate is enough:
# chunks are far below the embedding model's 512-token input limit (ADR 0002).
TOKENS_PER_WORD = 4 / 3


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text.split()) * TOKENS_PER_WORD)


def chunk_utterances(
    utterances: Sequence[Utterance],
    title: str,
    meeting_date: date | None = None,
    max_tokens: int = MAX_CHUNK_TOKENS,
    overlap: int = OVERLAP_UTTERANCES,
) -> list[Chunk]:
    """Split a meeting's utterances (in seq order) into overlapping speaker-turn windows."""
    windows = _windows([estimate_tokens(_line(u)) for u in utterances], max_tokens, overlap)
    return [_to_chunk(utterances[start:end], title, meeting_date) for start, end in windows]


def _windows(token_counts: Sequence[int], max_tokens: int, overlap: int) -> list[tuple[int, int]]:
    """[start, end) index ranges. Every window advances by at least one utterance."""
    windows: list[tuple[int, int]] = []
    start = 0
    while start < len(token_counts):
        end, used = start, 0
        while end < len(token_counts) and (end == start or used + token_counts[end] <= max_tokens):
            used += token_counts[end]
            end += 1
        windows.append((start, end))
        if end == len(token_counts):
            break
        # Overlap only when the window has more lines than the overlap, so the next one moves on
        start = end - overlap if end - start > overlap else end
    return windows


def _to_chunk(window: Sequence[Utterance], title: str, meeting_date: date | None) -> Chunk:
    first, last = window[0], window[-1]
    speakers = tuple(dict.fromkeys(u.speaker for u in window))
    end_s = last.end_s if last.end_s is not None else last.start_s
    text = "\n".join(_line(u) for u in window)
    header = _header(title, meeting_date, speakers, first.start_s, end_s)
    return Chunk(
        first_seq=first.seq,
        last_seq=last.seq,
        speakers=speakers,
        start_s=first.start_s,
        end_s=end_s,
        text=text,
        embedding_text=f"{header}\n{text}",
    )


def _line(utterance: Utterance) -> str:
    return f"{utterance.speaker}: {utterance.text}"


def _header(
    title: str, meeting_date: date | None, speakers: Sequence[str], start_s: float, end_s: float
) -> str:
    """'Meeting: Beta sync | 2026-11-30 | Speakers: Priya, Bob | 00:00:04-00:01:06'"""
    parts = [f"Meeting: {title}"]
    if meeting_date is not None:
        parts.append(meeting_date.isoformat())
    parts.append(f"Speakers: {', '.join(speakers)}")
    parts.append(f"{format_clock(start_s)}-{format_clock(end_s)}")
    return " | ".join(parts)
