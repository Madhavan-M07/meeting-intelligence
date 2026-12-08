"""Voice to transcript (ADR 0011): Gemini first (it tells speakers apart), local Whisper next.

GeminiTranscriber: one JSON-schema Gemini call with the audio attached.
FallbackTranscriber: tries each transcriber in order until one can do it.
"""

import logging
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from app.ai.errors import ModelCallError
from app.ai.prompts import load_prompt
from app.domain.errors import DependencyUnavailableError
from app.domain.transcript import AudioSegment, HeardAudio

logger = logging.getLogger(__name__)

PROMPT = "transcription_v1"
TRANSCRIPTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "segments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "start": {"type": "string"},
                    "speaker": {"type": "string"},
                    "text": {"type": "string"},
                },
                "required": ["start", "speaker", "text"],
            },
        }
    },
    "required": ["segments"],
}


class AudioModel(Protocol):
    @property
    def model_name(self) -> str: ...

    async def generate_json_from_audio(
        self, system: str, audio: bytes, mime_type: str, schema: Mapping[str, Any]
    ) -> dict[str, Any]: ...


class AudioTranscriber(Protocol):
    async def transcribe(self, audio: bytes, mime_type: str) -> HeardAudio: ...


class GeminiTranscriber:
    def __init__(self, model: AudioModel) -> None:
        self._model = model

    async def transcribe(self, audio: bytes, mime_type: str) -> HeardAudio:
        """The speaker turns heard. Raises DependencyUnavailableError if the model fails."""
        try:
            reply = await self._model.generate_json_from_audio(
                load_prompt(PROMPT), audio, mime_type, TRANSCRIPTION_SCHEMA
            )
        except ModelCallError as error:
            logger.warning("transcription failed: %s (%s)", self._model.model_name, error)
            raise DependencyUnavailableError(
                "transcription model (quota used up or not reachable; try again later)"
            ) from error
        return HeardAudio(
            parse_transcription_reply(reply), self._model.model_name, speakers_separated=True
        )


class FallbackTranscriber:
    """Tries each transcriber in order; the next one runs when one is unavailable."""

    def __init__(self, transcribers: Sequence[AudioTranscriber]) -> None:
        if not transcribers:
            raise ValueError("FallbackTranscriber needs at least one transcriber")
        self._transcribers = tuple(transcribers)

    async def transcribe(self, audio: bytes, mime_type: str) -> HeardAudio:
        """Raises the last DependencyUnavailableError if none can transcribe; a damaged file
        (UnreadableAudioError) is not retried.
        """
        for transcriber in self._transcribers[:-1]:
            try:
                return await transcriber.transcribe(audio, mime_type)
            except DependencyUnavailableError:
                logger.warning("transcriber unavailable; trying the next one")
        return await self._transcribers[-1].transcribe(audio, mime_type)


def parse_transcription_reply(reply: Mapping[str, Any]) -> tuple[AudioSegment, ...]:
    """The well-formed turns of the model's JSON; anything else is skipped."""
    raw = reply.get("segments")
    segments: list[AudioSegment] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        start, speaker, text = item.get("start"), item.get("speaker"), item.get("text")
        if isinstance(start, str) and isinstance(speaker, str) and isinstance(text, str):
            segments.append(AudioSegment(start, speaker, text))
    return tuple(segments)
