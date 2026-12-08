from pathlib import Path

import pytest

from app.domain.errors import LineError, TranscriptFormatError, UnsupportedFileTypeError
from app.ingestion.transcript_parser import parse_transcript

SAMPLES = Path(__file__).resolve().parents[4] / "data" / "sample-transcripts"


def test_dispatches_by_extension_case_insensitively() -> None:
    txt = parse_transcript(b"[00:00:01] A: hi", "notes.TXT")
    vtt = parse_transcript(b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v A>hi</v>", "call.vtt")

    assert txt.source_format == "txt"
    assert vtt.source_format == "vtt"


def test_strips_utf8_byte_order_mark() -> None:
    transcript = parse_transcript(
        b"\xef\xbb\xbfWEBVTT\n\n00:01.000 --> 00:02.000\n<v A>hi</v>", "x.vtt"
    )

    assert transcript.utterances[0].text == "hi"


def test_non_ascii_text_is_preserved() -> None:
    transcript = parse_transcript("[00:00:01] José: ¿Listo? 準備OK".encode(), "x.txt")

    assert transcript.utterances[0].speaker == "José"
    assert transcript.utterances[0].text == "¿Listo? 準備OK"


@pytest.mark.parametrize("filename", ["notes.pdf", "notes.docx", "notes", "audio.mp3"])
def test_rejects_unsupported_extensions(filename: str) -> None:
    with pytest.raises(UnsupportedFileTypeError) as caught:
        parse_transcript(b"anything", filename)

    assert caught.value.supported == (".txt", ".vtt")


def test_rejects_non_utf8_content() -> None:
    with pytest.raises(TranscriptFormatError) as caught:
        parse_transcript(b"\xff\xfe\x00bad", "x.txt")

    assert caught.value.errors == (LineError(None, "file is not valid UTF-8 text"),)


# ── The committed sample transcripts must always parse (they are demo data and eval input) ──


@pytest.mark.parametrize(
    ("filename", "speakers", "utterance_count"),
    [
        ("2026-11-30-beta-launch-sync.txt", ["Priya", "Chen", "Bob", "Sara"], 34),
        ("2026-12-02-q1-planning.txt", ["Aisha", "Priya", "Chen", "Marco"], 26),
        ("2026-12-03-onboarding-design-review.vtt", ["Sara", "Priya", "Bob"], 10),
    ],
)
def test_sample_transcripts_parse(filename: str, speakers: list[str], utterance_count: int) -> None:
    transcript = parse_transcript((SAMPLES / filename).read_bytes(), filename)

    assert transcript.speakers == speakers
    assert len(transcript.utterances) == utterance_count


def test_broken_sample_is_rejected_with_line_numbers() -> None:
    path = SAMPLES / "invalid" / "broken-example.txt"

    with pytest.raises(TranscriptFormatError) as caught:
        parse_transcript(path.read_bytes(), path.name)

    assert caught.value.errors == (
        LineError(1, "text before the first timestamped line"),
        LineError(3, "missing speaker label (expected 'Speaker: text')"),
        LineError(5, "timestamp goes backwards"),
        LineError(6, "invalid timestamp [00:12:99]"),
    )
