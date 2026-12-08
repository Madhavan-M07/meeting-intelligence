import pytest

from app.domain.errors import LineError, TranscriptFormatError
from app.domain.transcript import Utterance
from app.ingestion.vtt_parser import MERGE_GAP_S, parse_vtt


def vtt(*cues: str) -> str:
    return "WEBVTT\n\n" + "\n\n".join(cues) + "\n"


def errors_of(text: str) -> tuple[LineError, ...]:
    with pytest.raises(TranscriptFormatError) as caught:
        parse_vtt(text)
    return caught.value.errors


def test_parses_voice_tags_with_start_and_end_times() -> None:
    transcript = parse_vtt(
        vtt(
            "00:00:01.000 --> 00:00:04.000\n<v Priya>Let's ship Friday.</v>",
            "00:00:10.000 --> 00:00:12.500\n<v Bob>QA needs two days.</v>",
        )
    )

    assert transcript.source_format == "vtt"
    assert transcript.utterances == (
        Utterance(0, "Priya", 1.0, 4.0, "Let's ship Friday."),
        Utterance(1, "Bob", 10.0, 12.5, "QA needs two days."),
    )


def test_accepts_cue_identifiers_and_hourless_timings() -> None:
    transcript = parse_vtt(vtt("intro-1\n00:01.000 --> 00:03.000\n<v A>hello</v>"))

    assert transcript.utterances[0].start_s == 1.0


def test_zoom_style_name_prefix_is_used_as_speaker() -> None:
    transcript = parse_vtt(vtt("00:00:01.000 --> 00:00:02.000\nPriya Sharma: Hello everyone"))

    assert transcript.utterances[0].speaker == "Priya Sharma"
    assert transcript.utterances[0].text == "Hello everyone"


def test_voice_tag_with_class_and_multiline_payload() -> None:
    transcript = parse_vtt(
        vtt("00:00:01.000 --> 00:00:03.000\n<v.loud Chen>First line\nsecond <i>line</i></v>")
    )

    assert transcript.utterances[0].speaker == "Chen"
    assert transcript.utterances[0].text == "First line second line"


def test_entities_and_inline_tags_are_cleaned() -> None:
    transcript = parse_vtt(
        vtt("00:00:01.000 --> 00:00:03.000\n<v A>R&amp;D <c.yellow>budget</c> &lt;draft&gt;</v>")
    )

    assert transcript.utterances[0].text == "R&D budget <draft>"


def test_consecutive_cues_from_same_speaker_are_merged() -> None:
    transcript = parse_vtt(
        vtt(
            "00:00:01.000 --> 00:00:03.000\n<v Sara>Okay, I'll share</v>",
            "00:00:03.500 --> 00:00:05.000\n<v Sara>my screen.</v>",
        )
    )

    assert transcript.utterances == (Utterance(0, "Sara", 1.0, 5.0, "Okay, I'll share my screen."),)


def test_same_speaker_after_a_long_pause_is_a_new_utterance() -> None:
    gap_end = 3.0 + MERGE_GAP_S + 1
    transcript = parse_vtt(
        vtt(
            "00:00:01.000 --> 00:00:03.000\n<v Sara>First thought.</v>",
            f"00:00:{gap_end:06.3f} --> 00:00:09.000\n<v Sara>Second thought.</v>",
        )
    )

    assert len(transcript.utterances) == 2


def test_cue_with_two_voices_is_split() -> None:
    transcript = parse_vtt(vtt("00:00:01.000 --> 00:00:03.000\n<v A>Ready?</v> <v B>Yes.</v>"))

    assert [(u.speaker, u.text) for u in transcript.utterances] == [("A", "Ready?"), ("B", "Yes.")]


def test_note_and_style_blocks_are_skipped() -> None:
    transcript = parse_vtt(
        vtt(
            "NOTE exported from Teams",
            "STYLE\n::cue { color: lime }",
            "00:00:01.000 --> 00:00:02.000\n<v A>hello</v>",
        )
    )

    assert len(transcript.utterances) == 1


def test_empty_cues_are_ignored() -> None:
    transcript = parse_vtt(
        vtt(
            "00:00:01.000 --> 00:00:02.000\n<v A></v>", "00:00:05.000 --> 00:00:06.000\n<v B>hi</v>"
        )
    )

    assert [u.speaker for u in transcript.utterances] == ["B"]


def test_cue_with_timing_but_no_text_is_skipped() -> None:
    transcript = parse_vtt(
        vtt("00:00:01.000 --> 00:00:02.000", "00:00:05.000 --> 00:00:06.000\n<v B>hi</v>")
    )

    assert [u.text for u in transcript.utterances] == ["hi"]


def test_text_before_first_voice_tag_is_reported_not_dropped() -> None:
    errors = errors_of(vtt("00:00:01.000 --> 00:00:02.000\nhello <v B>hi</v>"))

    assert errors == (LineError(3, "cue has no speaker label (expected <v Name> or 'Name: text')"),)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("hello\n", LineError(1, "missing 'WEBVTT' header on the first line")),
        ("", LineError(1, "missing 'WEBVTT' header on the first line")),
        (
            vtt("00:00:01.000 --> 00:00:02.000\nno speaker here"),
            LineError(3, "cue has no speaker label (expected <v Name> or 'Name: text')"),
        ),
        (
            vtt("cue-1\n<v A>no timing</v>"),
            LineError(3, "cue has no timing line ('start --> end')"),
        ),
        (
            vtt("00:00:99.000 --> 00:00:02.000\n<v A>bad</v>"),
            LineError(3, "invalid cue timing '00:00:99.000 --> 00:00:02.000'"),
        ),
        (
            vtt("00:00:05.000 --> 00:00:02.000\n<v A>bad</v>"),
            LineError(3, "cue ends before it starts"),
        ),
        (vtt(), LineError(None, "no utterances found")),
    ],
)
def test_reports_each_kind_of_problem(text: str, expected: LineError) -> None:
    assert errors_of(text) == (expected,)


def test_backwards_cue_is_reported_with_its_line() -> None:
    errors = errors_of(
        vtt(
            "00:00:10.000 --> 00:00:11.000\n<v A>later</v>",
            "00:00:02.000 --> 00:00:03.000\n<v B>earlier</v>",
        )
    )

    assert errors == (LineError(6, "timestamp goes backwards"),)
