import pytest

from app.domain.errors import LineError, TranscriptFormatError
from app.ingestion.parsing import (
    MAX_REPORTED_ERRORS,
    DraftUtterance,
    assemble,
    parse_clock,
    split_speaker,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("00:00:00", 0.0),
        ("01:02:03", 3723.0),
        ("1:02:03", 3723.0),
        ("12:22", 742.0),
        ("75:10", 4510.0),  # minutes-only format beyond one hour
        ("00:12:22.5", 742.5),
        ("00:12:22.250", 742.25),
        ("00:12:22,500", 742.5),  # SRT-style comma
        (" 00:00:07 ", 7.0),
    ],
)
def test_parse_clock_accepts_valid_formats(value: str, expected: float) -> None:
    assert parse_clock(value) == expected


@pytest.mark.parametrize("value", ["", "abc", "12", "00:60:00", "00:00:60", "12:99", "1:2:3"])
def test_parse_clock_rejects_invalid_values(value: str) -> None:
    assert parse_clock(value) is None


def test_assemble_fills_missing_end_times_from_next_start() -> None:
    drafts = [
        DraftUtterance(line=1, speaker="A", start_s=0.0, parts=["one"]),
        DraftUtterance(line=2, speaker="B", start_s=5.0, parts=["two"]),
    ]

    transcript = assemble("txt", drafts, [])

    assert [u.end_s for u in transcript.utterances] == [5.0, None]
    assert [u.seq for u in transcript.utterances] == [0, 1]


def test_assemble_rejects_empty_input() -> None:
    with pytest.raises(TranscriptFormatError) as caught:
        assemble("txt", [], [])

    assert caught.value.errors == (LineError(None, "no utterances found"),)


def test_assemble_sorts_errors_file_level_first_then_by_line() -> None:
    errors = [LineError(9, "b"), LineError(None, "file"), LineError(2, "a")]
    drafts = [DraftUtterance(line=1, speaker="A", start_s=0.0, parts=["x"])]

    with pytest.raises(TranscriptFormatError) as caught:
        assemble("txt", drafts, errors)

    assert [e.line for e in caught.value.errors] == [None, 2, 9]


def test_assemble_caps_reported_errors() -> None:
    errors = [LineError(n, "bad") for n in range(1, MAX_REPORTED_ERRORS + 11)]

    with pytest.raises(TranscriptFormatError) as caught:
        assemble("txt", [], errors)

    reported = caught.value.errors
    assert len(reported) == MAX_REPORTED_ERRORS + 1
    assert reported[-1] == LineError(None, "...and 10 more problems")


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Priya: hello", ("Priya", "hello")),
        ("Dr. Mary-Jane O'Neil: Note: a colon", ("Dr. Mary-Jane O'Neil", "Note: a colon")),
        ("Priya: see https://example.com", ("Priya", "see https://example.com")),
        ("Priya:", ("Priya", "")),
    ],
)
def test_split_speaker_accepts_speaker_labels(line: str, expected: tuple[str, str]) -> None:
    assert split_speaker(line) == expected


@pytest.mark.parametrize(
    "line",
    [
        "no colon here",
        "check https://example.com",
        "We agreed on three things today: scope, budget, dates",
    ],
)
def test_split_speaker_rejects_urls_and_sentences(line: str) -> None:
    assert split_speaker(line) is None
