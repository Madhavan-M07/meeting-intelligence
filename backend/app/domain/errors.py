"""Domain errors. Raised by inner layers; mapped to HTTP responses only in `app/api/errors.py`."""

from collections.abc import Sequence
from dataclasses import dataclass


class DomainError(Exception):
    """Base class for expected, user-facing errors."""


@dataclass(frozen=True, slots=True)
class LineError:
    """A problem in an uploaded file. `line` is 1-based, or None for whole-file problems."""

    line: int | None
    reason: str


class TranscriptFormatError(DomainError):
    """The transcript could not be parsed. Carries every problem found, not just the first."""

    def __init__(self, errors: Sequence[LineError]) -> None:
        self.errors: tuple[LineError, ...] = tuple(errors)
        super().__init__(f"Transcript format is invalid: {len(self.errors)} problem(s) found")


class NoSpeechFoundError(DomainError):
    """An audio file in which the transcription model heard no speech."""

    def __init__(self) -> None:
        super().__init__("No speech was found in the audio file")


class UnreadableAudioError(DomainError):
    """The file has an audio extension but cannot be decoded (damaged, or not really audio)."""

    def __init__(self) -> None:
        super().__init__("The audio file could not be read; it may be damaged")


class MeetingNotFoundError(DomainError):
    def __init__(self, meeting_id: object) -> None:
        self.meeting_id = meeting_id
        super().__init__(f"Meeting {meeting_id} not found")


class MeetingNotReadyError(DomainError):
    """The meeting is still processing, or failed: it has no transcript index to work from."""

    def __init__(self, meeting_id: object) -> None:
        self.meeting_id = meeting_id
        super().__init__(f"Meeting {meeting_id} is not ready")


class ConversationNotFoundError(DomainError):
    def __init__(self, conversation_id: object) -> None:
        self.conversation_id = conversation_id
        super().__init__(f"Conversation {conversation_id} not found")


class InvalidCursorError(DomainError):
    """A pagination cursor that was not produced by this API, or was altered."""


class DependencyUnavailableError(DomainError):
    """A backing service (e.g. the database) cannot be reached."""

    def __init__(self, dependency: str) -> None:
        self.dependency = dependency
        super().__init__(f"Dependency unavailable: {dependency}")


class UploadTooLargeError(DomainError):
    def __init__(self, max_bytes: int) -> None:
        self.max_bytes = max_bytes
        super().__init__(f"File is larger than the {max_bytes // (1024 * 1024)} MB limit")


class UnsupportedFileTypeError(DomainError):
    def __init__(self, filename: str, supported: Sequence[str]) -> None:
        self.filename = filename
        self.supported: tuple[str, ...] = tuple(supported)
        super().__init__(
            f"Unsupported file type for '{filename}'. Supported: {', '.join(self.supported)}"
        )
