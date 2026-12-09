"""Building the context the answer model may cite: transcript lines labelled S1, S2, ...
(docs/api.md, B3). Pure functions over domain objects.
"""

from collections.abc import Iterable, Sequence
from dataclasses import replace
from uuid import UUID

from app.domain.answer import ContextLine
from app.domain.chunk import ChunkHit
from app.domain.transcript import Utterance


def number_lines(
    hits: Sequence[ChunkHit], utterances: Sequence[Sequence[Utterance]]
) -> tuple[ContextLine, ...]:
    """Label the found lines S1, S2, ... Chunks overlap by one utterance, so each line is kept
    once. Meetings come in the order of their best chunk; lines in transcript order.
    """
    titles: dict[UUID, str] = {}
    lines_by_meeting: dict[UUID, dict[int, Utterance]] = {}
    for hit, chunk_lines in zip(hits, utterances, strict=True):
        titles.setdefault(hit.meeting_id, hit.meeting_title)
        lines = lines_by_meeting.setdefault(hit.meeting_id, {})
        for utterance in chunk_lines:
            lines[utterance.seq] = utterance
    return number_utterances(
        (meeting_id, titles[meeting_id], [lines[seq] for seq in sorted(lines)])
        for meeting_id, lines in lines_by_meeting.items()
    )


def merge_lines(*line_sets: Sequence[ContextLine]) -> tuple[ContextLine, ...]:
    """One context from several: each line once, meetings in order of first appearance, lines in
    transcript order, relabelled S1, S2, ...
    """
    by_meeting: dict[UUID, dict[int, ContextLine]] = {}
    for lines in line_sets:
        for line in lines:
            by_meeting.setdefault(line.meeting_id, {}).setdefault(line.seq, line)
    ordered = [lines[seq] for lines in by_meeting.values() for seq in sorted(lines)]
    return tuple(replace(line, label=f"S{n}") for n, line in enumerate(ordered, start=1))


def number_utterances(
    groups: Iterable[tuple[UUID, str, Sequence[Utterance]]],
) -> tuple[ContextLine, ...]:
    """Label lines S1, S2, ... across meetings, keeping the given order."""
    numbered: list[ContextLine] = []
    for meeting_id, title, utterances in groups:
        for u in utterances:
            label = f"S{len(numbered) + 1}"
            numbered.append(
                ContextLine(label, meeting_id, title, u.seq, u.speaker, u.start_s, u.text)
            )
    return tuple(numbered)
