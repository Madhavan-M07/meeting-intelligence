from app.domain.transcript import AudioSegment
from app.ingestion.audio_segments import UNKNOWN_SPEAKER, clean_speaker, segments_to_text
from app.ingestion.txt_parser import parse_txt


def test_turns_become_canonical_lines() -> None:
    text = segments_to_text(
        [
            AudioSegment("00:05", "Priya", "Let's ship on Friday."),
            AudioSegment("1:02:03", "Speaker 2", "QA needs two days."),
        ]
    )

    assert text == (
        "[00:00:05] Priya: Let's ship on Friday.\n[01:02:03] Speaker 2: QA needs two days."
    )


def test_output_is_always_a_valid_transcript() -> None:
    text = segments_to_text(
        [
            AudioSegment("00:10", "Dr. Ana: Lead", "First.\nSecond line."),
            AudioSegment("00:04", "[Bob]", "Clock went backwards."),
            AudioSegment("soon", "", "Unreadable clock, no speaker."),
            AudioSegment("00:20", "A very long speaker label here", "Long label."),
        ]
    )

    lines = parse_txt(text).utterances
    assert [(u.start_s, u.speaker, u.text) for u in lines] == [
        (10.0, "Dr. Ana Lead", "First. Second line."),
        (10.0, "Bob", "Clock went backwards."),
        (10.0, UNKNOWN_SPEAKER, "Unreadable clock, no speaker."),
        (20.0, "A very long speaker", "Long label."),
    ]


def test_turns_without_text_are_dropped() -> None:
    assert segments_to_text([AudioSegment("00:01", "Priya", "   ")]) == ""


def test_speaker_label_is_capped_in_length() -> None:
    assert len(clean_speaker("x" * 100)) == 60
