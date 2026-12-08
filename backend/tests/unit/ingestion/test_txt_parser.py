import pytest

from app.domain.errors import LineError, TranscriptFormatError
from app.domain.transcript import Utterance
from app.ingestion.txt_parser import parse_txt


def errors_of(text: str) -> tuple[LineError, ...]:
    with pytest.raises(TranscriptFormatError) as caught:
        parse_txt(text)
    return caught.value.errors


def test_parses_utterances_with_speakers_and_times() -> None:
    transcript = parse_txt(
        "[00:12:22] Priya: Let's ship the beta on Friday.\n"
        "[00:12:31] Bob: Agreed, but QA needs two more days.\n"
    )

    assert transcript.source_format == "txt"
    assert transcript.utterances == (
        Utterance(0, "Priya", 742.0, 751.0, "Let's ship the beta on Friday."),
        Utterance(1, "Bob", 751.0, None, "Agreed, but QA needs two more days."),
    )
    assert transcript.speakers == ["Priya", "Bob"]
    assert transcript.duration_s == 751.0


def test_line_without_timestamp_continues_previous_utterance() -> None:
    transcript = parse_txt(
        "[00:00:01] Chen: The bug is in token refresh.\n"
        "   We just haven't found where.   \n"
        "[laughs]\n"
    )

    assert transcript.utterances[0].text == (
        "The bug is in token refresh. We just haven't found where. [laughs]"
    )


def test_bracketed_number_without_colon_continues_previous_utterance() -> None:
    transcript = parse_txt("[00:00:01] A: Two options:\n[1] ship Friday\n[2] slip a week\n")

    assert transcript.utterances[0].text == "Two options: [1] ship Friday [2] slip a week"


def test_blank_lines_and_windows_line_endings_are_ignored() -> None:
    transcript = parse_txt("\r\n[00:00:01] A: one\r\n\r\n[00:00:02] B: two\r\n")

    assert [u.text for u in transcript.utterances] == ["one", "two"]


def test_accepts_minutes_only_and_fractional_timestamps() -> None:
    transcript = parse_txt("[12:22] A: one\n[00:12:23.5] B: two\n")

    assert [u.start_s for u in transcript.utterances] == [742.0, 743.5]


def test_speaker_is_text_before_first_colon() -> None:
    transcript = parse_txt("[00:00:01] Dr. Mary-Jane O'Neil: Note: this has a colon.\n")

    utterance = transcript.utterances[0]
    assert utterance.speaker == "Dr. Mary-Jane O'Neil"
    assert utterance.text == "Note: this has a colon."


def test_equal_timestamps_are_allowed() -> None:
    transcript = parse_txt("[00:00:01] A: one\n[00:00:01] B: two\n")

    assert len(transcript.utterances) == 2


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("intro\n[00:00:01] A: hi", LineError(1, "text before the first timestamped line")),
        (
            "[00:00:01] no speaker here",
            LineError(1, "missing speaker label (expected 'Speaker: text')"),
        ),
        ("[00:00:01] A: hi\n[00:12:99] B: bad", LineError(2, "invalid timestamp [00:12:99]")),
        ("[00:00:05] A: hi\n[00:00:04] B: earlier", LineError(2, "timestamp goes backwards")),
        ("[00:00:01] A:", LineError(1, "utterance has no text")),
        ("", LineError(None, "no utterances found")),
        ("\n  \n", LineError(None, "no utterances found")),
    ],
)
def test_reports_each_kind_of_problem(text: str, expected: LineError) -> None:
    assert errors_of(text) == (expected,)


def test_reports_all_problems_together_in_line_order() -> None:
    errors = errors_of(
        "preamble\n[00:00:05] A: fine\n[00:00:06] missing speaker\n[00:00:01] B: backwards\n"
    )

    assert [e.line for e in errors] == [1, 3, 4]
