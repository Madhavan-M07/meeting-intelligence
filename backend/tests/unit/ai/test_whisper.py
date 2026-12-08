"""WhisperTranscriber with the real model replaced: no download, no audio decoding."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, BinaryIO

import av
import pytest

from app.ai.whisper import SPEAKER, SpeechModel, WhisperTranscriber, sentences
from app.domain.errors import DependencyUnavailableError, UnreadableAudioError
from app.domain.transcript import AudioSegment, HeardAudio

pytestmark = pytest.mark.anyio


@dataclass
class Word:
    start: float
    word: str


@dataclass
class Segment:
    start: float
    text: str
    words: Sequence[Word] | None = None


def segment_of(*words: tuple[float, str]) -> Segment:
    return Segment(words[0][0], "".join(w for _, w in words), [Word(s, w) for s, w in words])


class StubModel:
    def __init__(self, segments: Iterable[Segment] = (), error: Exception | None = None) -> None:
        self.segments = list(segments)
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def transcribe(
        self, audio: BinaryIO, *, beam_size: int, vad_filter: bool, word_timestamps: bool
    ) -> tuple[Iterable[Segment], Any]:
        self.calls.append(
            {"audio": audio.read(), "vad_filter": vad_filter, "word_timestamps": word_timestamps}
        )

        def lazily() -> Iterable[Segment]:  # like faster-whisper: decoding errors come later
            if self.error:
                raise self.error
            yield from self.segments

        return lazily(), None


def whisper_with(model: StubModel, loads: list[str] | None = None) -> WhisperTranscriber:
    def load(size: str, cache_dir: str | None) -> SpeechModel:
        if loads is not None:
            loads.append(size)
        return model

    return WhisperTranscriber("base", load=load)


def test_each_sentence_becomes_a_turn_at_its_first_word() -> None:
    spoken = [
        segment_of((0.0, " Hi,"), (0.4, " I'm"), (0.6, " Priya."), (2.0, " Ready?")),
        segment_of((6.5, " Yes."), (7.0, " This"), (7.3, " is")),
        segment_of((8.0, " Marco")),
    ]

    assert sentences(spoken) == [
        (0.0, "Hi, I'm Priya."),
        (2.0, "Ready?"),
        (6.5, "Yes."),
        (7.0, "This is Marco"),
    ]


def test_a_segment_without_word_timings_is_kept_whole() -> None:
    assert sentences([Segment(3.0, " No words here. Two sentences.")]) == [
        (3.0, "No words here. Two sentences.")
    ]


async def test_turns_have_clock_times_and_one_placeholder_speaker() -> None:
    model = StubModel([segment_of((65.0, " Ship"), (65.5, " it."))])

    heard = await whisper_with(model).transcribe(b"audio", "audio/wav")

    assert heard == HeardAudio(
        (AudioSegment("00:01:05", SPEAKER, "Ship it."),), "whisper-base", speakers_separated=False
    )
    assert model.calls == [{"audio": b"audio", "vad_filter": True, "word_timestamps": True}]


async def test_the_model_is_loaded_once() -> None:
    loads: list[str] = []
    whisper = whisper_with(StubModel(), loads)

    await whisper.transcribe(b"a", "audio/wav")
    await whisper.transcribe(b"b", "audio/wav")

    assert loads == ["base"]


async def test_a_file_that_cannot_be_decoded_is_unreadable() -> None:
    damaged = StubModel(error=av.error.InvalidDataError(1094995529, "Invalid data found"))

    with pytest.raises(UnreadableAudioError):
        await whisper_with(damaged).transcribe(b"not audio", "audio/mp3")


async def test_a_model_that_cannot_load_is_unavailable() -> None:
    def broken(size: str, cache_dir: str | None) -> SpeechModel:
        raise OSError("no network to download the model")

    with pytest.raises(DependencyUnavailableError, match="whisper-base"):
        await WhisperTranscriber("base", load=broken).transcribe(b"a", "audio/wav")
