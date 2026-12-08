from collections.abc import Mapping
from typing import Any

import pytest

from app.ai.errors import ModelCallError
from app.ai.prompts import load_prompt
from app.ai.transcriber import (
    PROMPT,
    TRANSCRIPTION_SCHEMA,
    FallbackTranscriber,
    GeminiTranscriber,
    parse_transcription_reply,
)
from app.domain.errors import DependencyUnavailableError, UnreadableAudioError
from app.domain.transcript import AudioSegment, HeardAudio
from tests.fakes import FakeTranscriber

pytestmark = pytest.mark.anyio


class StubAudioModel:
    model_name = "stub-audio"

    def __init__(self, reply: dict[str, Any] | None = None, fail: bool = False) -> None:
        self.reply = reply or {}
        self.fail = fail
        self.calls: list[tuple[str, bytes, str, Mapping[str, Any]]] = []

    async def generate_json_from_audio(
        self, system: str, audio: bytes, mime_type: str, schema: Mapping[str, Any]
    ) -> dict[str, Any]:
        self.calls.append((system, audio, mime_type, schema))
        if self.fail:
            raise ModelCallError("stub: HTTP 429", unavailable=True)
        return self.reply


async def test_sends_the_audio_with_the_versioned_prompt_and_schema() -> None:
    model = StubAudioModel({"segments": [{"start": "00:01", "speaker": "Priya", "text": "Hi."}]})

    heard = await GeminiTranscriber(model).transcribe(b"audio", "audio/mp3")

    assert heard == HeardAudio(
        (AudioSegment("00:01", "Priya", "Hi."),), "stub-audio", speakers_separated=True
    )
    assert model.calls == [(load_prompt(PROMPT), b"audio", "audio/mp3", TRANSCRIPTION_SCHEMA)]


async def test_a_failed_model_call_means_transcription_is_unavailable() -> None:
    with pytest.raises(DependencyUnavailableError, match="try again later"):
        await GeminiTranscriber(StubAudioModel(fail=True)).transcribe(b"audio", "audio/mp3")


def test_malformed_turns_are_skipped() -> None:
    reply = {
        "segments": [
            {"start": "00:01", "speaker": "Priya", "text": "Kept."},
            {"start": 5, "speaker": "Bob", "text": "Number clock."},
            {"speaker": "Bob", "text": "No clock."},
            "not an object",
        ]
    }

    assert parse_transcription_reply(reply) == (AudioSegment("00:01", "Priya", "Kept."),)


def test_a_reply_without_segments_has_none() -> None:
    assert parse_transcription_reply({"segments": "nope"}) == ()
    assert parse_transcription_reply({}) == ()


TURN = AudioSegment("00:01", "Speaker", "Hi.")


async def test_fallback_uses_the_first_transcriber_that_works() -> None:
    gemini = FakeTranscriber(fail=True, model="gemini")
    whisper = FakeTranscriber([TURN], model="whisper-base", speakers_separated=False)

    heard = await FallbackTranscriber([gemini, whisper]).transcribe(b"audio", "audio/wav")

    assert heard == HeardAudio((TURN,), "whisper-base", speakers_separated=False)
    assert gemini.calls == whisper.calls == [(b"audio", "audio/wav")]


async def test_fallback_skips_the_rest_once_one_works() -> None:
    gemini = FakeTranscriber([TURN], model="gemini")
    whisper = FakeTranscriber([TURN], model="whisper-base")

    heard = await FallbackTranscriber([gemini, whisper]).transcribe(b"audio", "audio/wav")

    assert heard.model == "gemini"
    assert whisper.calls == []


async def test_fallback_reports_the_last_failure() -> None:
    transcribers = [FakeTranscriber(fail=True, model="a"), FakeTranscriber(fail=True, model="b")]

    with pytest.raises(DependencyUnavailableError, match="model b"):
        await FallbackTranscriber(transcribers).transcribe(b"audio", "audio/wav")


async def test_a_damaged_file_is_not_retried() -> None:
    class Damaged(FakeTranscriber):
        async def transcribe(self, audio: bytes, mime_type: str) -> HeardAudio:
            self.calls.append((audio, mime_type))
            raise UnreadableAudioError()

    damaged, whisper = Damaged(), FakeTranscriber([TURN])

    with pytest.raises(UnreadableAudioError):
        await FallbackTranscriber([damaged, whisper]).transcribe(b"audio", "audio/wav")
    assert whisper.calls == []
