from datetime import date
from itertools import pairwise
from pathlib import Path

import pytest

from app.domain.transcript import Utterance, format_clock
from app.ingestion.chunker import (
    MAX_CHUNK_TOKENS,
    _windows,
    chunk_utterances,
    estimate_tokens,
)
from app.ingestion.transcript_parser import parse_transcript

SAMPLES = Path(__file__).resolve().parents[4] / "data" / "sample-transcripts"


def utterance(seq: int, speaker: str = "Priya", words: int = 3) -> Utterance:
    return Utterance(seq, speaker, float(seq * 10), float(seq * 10 + 9), " ".join(["word"] * words))


# --- window boundaries (pure index arithmetic) ---------------------------------------------


def test_everything_fits_in_one_window() -> None:
    assert _windows([10, 10, 10], max_tokens=100, overlap=1) == [(0, 3)]


def test_windows_share_one_utterance() -> None:
    assert _windows([40, 40, 40, 40, 40], max_tokens=100, overlap=1) == [
        (0, 2),
        (1, 3),
        (2, 4),
        (3, 5),
    ]


def test_too_long_utterance_is_its_own_window_and_is_not_repeated() -> None:
    assert _windows([10, 500, 10], max_tokens=100, overlap=1) == [(0, 1), (1, 2), (2, 3)]


def test_no_window_holds_only_the_overlap_line_at_the_end() -> None:
    assert _windows([60, 30, 60], max_tokens=100, overlap=1) == [(0, 2), (1, 3)]


def test_without_overlap_windows_are_disjoint() -> None:
    assert _windows([60, 60, 60], max_tokens=100, overlap=0) == [(0, 1), (1, 2), (2, 3)]


def test_empty_input_gives_no_windows() -> None:
    assert _windows([], max_tokens=100, overlap=1) == []


@pytest.mark.parametrize("counts", [[1] * 50, [99, 1] * 20, [150] * 7, [5, 400, 5, 400, 5]])
def test_windows_cover_every_utterance_in_order_and_always_advance(counts: list[int]) -> None:
    windows = _windows(counts, max_tokens=100, overlap=1)

    covered = sorted({i for start, end in windows for i in range(start, end)})
    assert covered == list(range(len(counts)))
    assert all(b[0] > a[0] for a, b in pairwise(windows))


# --- chunk content -------------------------------------------------------------------------


def test_chunk_carries_seq_range_speakers_times_and_text() -> None:
    [chunk] = chunk_utterances(
        [utterance(0, "Priya"), utterance(1, "Bob"), utterance(2, "Priya")],
        title="Beta sync",
        meeting_date=date(2026, 11, 30),
    )

    assert (chunk.first_seq, chunk.last_seq) == (0, 2)
    assert chunk.speakers == ("Priya", "Bob")
    assert (chunk.start_s, chunk.end_s) == (0.0, 29.0)
    assert chunk.text == "Priya: word word word\nBob: word word word\nPriya: word word word"


def test_header_is_only_in_the_embedding_text() -> None:
    [chunk] = chunk_utterances([utterance(0), utterance(1, "Bob")], title="Beta sync")

    assert chunk.embedding_text == (
        "Meeting: Beta sync | Speakers: Priya, Bob | 00:00:00-00:00:19\n" + chunk.text
    )
    assert "Meeting:" not in chunk.text


def test_header_includes_the_date_when_known() -> None:
    [chunk] = chunk_utterances([utterance(0)], title="Q1", meeting_date=date(2026, 12, 2))

    assert chunk.embedding_text.startswith("Meeting: Q1 | 2026-12-02 | Speakers: Priya | ")


def test_last_utterance_without_end_time_ends_at_its_start() -> None:
    [chunk] = chunk_utterances([Utterance(0, "Priya", 5.0, None, "Last words")], title="T")

    assert chunk.end_s == 5.0


def test_estimate_tokens_counts_words() -> None:
    assert estimate_tokens("") == 0
    assert estimate_tokens("one two three") == 4  # 3 words x 4/3


def test_format_clock() -> None:
    assert format_clock(742.9) == "00:12:22"
    assert format_clock(3723) == "01:02:03"


# --- on a real sample ----------------------------------------------------------------------


def test_sample_meeting_is_split_into_minute_sized_overlapping_chunks() -> None:
    path = SAMPLES / "2026-11-30-beta-launch-sync.txt"
    transcript = parse_transcript(path.read_bytes(), path.name)

    chunks = chunk_utterances(transcript.utterances, title="Beta launch sync")

    assert len(chunks) >= 4  # a 4-minute meeting is several chunks, not one or two
    assert chunks[0].first_seq == 0
    assert chunks[-1].last_seq == len(transcript.utterances) - 1
    for previous, current in pairwise(chunks):
        assert current.first_seq == previous.last_seq  # one shared line
    for chunk in chunks:
        lines = chunk.last_seq - chunk.first_seq + 1
        assert lines == 1 or estimate_tokens(chunk.text) <= MAX_CHUNK_TOKENS + lines
