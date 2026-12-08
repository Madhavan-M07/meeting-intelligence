"""Entry point for parsing an uploaded transcript: decode, pick a parser by extension, parse."""

from collections.abc import Callable
from pathlib import PurePath

from app.domain.errors import LineError, TranscriptFormatError, UnsupportedFileTypeError
from app.domain.transcript import Transcript
from app.ingestion.txt_parser import parse_txt
from app.ingestion.vtt_parser import parse_vtt

_PARSERS: dict[str, Callable[[str], Transcript]] = {
    ".txt": parse_txt,
    ".vtt": parse_vtt,
}
SUPPORTED_EXTENSIONS = tuple(_PARSERS)


def parse_transcript(content: bytes, filename: str) -> Transcript:
    """Parse raw upload bytes.

    Raises UnsupportedFileTypeError for unknown extensions and TranscriptFormatError
    (with every problem found) for invalid content. Size limits are enforced by the API layer.
    """
    extension = PurePath(filename).suffix.lower()
    parser = _PARSERS.get(extension)
    if parser is None:
        raise UnsupportedFileTypeError(filename, SUPPORTED_EXTENSIONS)

    try:
        text = content.decode("utf-8-sig")  # also strips a byte-order mark if present
    except UnicodeDecodeError as error:
        raise TranscriptFormatError([LineError(None, "file is not valid UTF-8 text")]) from error

    return parser(text)
