"""Voice to transcript use case (ADR 0011): audio in, a draft canonical transcript out.

Nothing is stored. The user reviews the draft (e.g. renames "Speaker 1"), then uploads it as an
ordinary transcript, so meetings made from audio go through exactly the same pipeline.
"""

from pathlib import PurePath

from app.domain.errors import (
    DependencyUnavailableError,
    NoSpeechFoundError,
    UnsupportedFileTypeError,
    UploadTooLargeError,
)
from app.domain.transcript import TranscribedAudio
from app.ingestion.audio_segments import segments_to_text
from app.ingestion.txt_parser import parse_txt
from app.services.ports import Transcriber

# Audio types accepted (docs/product-spec.md) and the MIME type the model is told
AUDIO_TYPES = {".mp3": "audio/mp3", ".wav": "audio/wav", ".m4a": "audio/mp4"}


class TranscriptionService:
    def __init__(self, transcriber: Transcriber | None, max_audio_bytes: int) -> None:
        self._transcriber = transcriber
        self._max_audio_bytes = max_audio_bytes

    async def transcribe(self, audio: bytes, filename: str) -> TranscribedAudio:
        """Raises UploadTooLargeError, UnsupportedFileTypeError, NoSpeechFoundError,
        UnreadableAudioError, or DependencyUnavailableError when no model can transcribe it.
        """
        if len(audio) > self._max_audio_bytes:
            raise UploadTooLargeError(self._max_audio_bytes)
        mime_type = AUDIO_TYPES.get(PurePath(filename).suffix.lower())
        if mime_type is None:
            raise UnsupportedFileTypeError(filename, tuple(AUDIO_TYPES))
        if not audio:
            raise NoSpeechFoundError()
        if self._transcriber is None:
            raise DependencyUnavailableError(
                "voice transcription (set GEMINI_API_KEY, or WHISPER_MODEL for the local model)"
            )

        heard = await self._transcriber.transcribe(audio, mime_type)
        text = segments_to_text(heard.segments)
        if not text:
            raise NoSpeechFoundError()
        # The formatter only writes valid lines, so this parse checks it and counts the result
        transcript = parse_txt(text)
        return TranscribedAudio(
            text=text + "\n",
            speakers=transcript.speakers,
            line_count=len(transcript.utterances),
            duration_s=transcript.duration_s,
            model=heard.model,
            speakers_separated=heard.speakers_separated,
        )
