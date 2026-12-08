"""Local speech to text with faster-whisper (ADR 0011): the fallback when Gemini can't transcribe.

Free, offline and unlimited, but it cannot tell voices apart: every turn gets the same placeholder
speaker, and the user names the speakers while reviewing the draft. To make that possible, each
sentence becomes its own line (Whisper's own segments often run across a change of speaker).
It runs on the CPU, one recording at a time, in a worker thread so the server keeps answering
other requests.
"""

import asyncio
import io
import logging
from collections.abc import Callable, Iterable, Sequence
from typing import Any, BinaryIO, Protocol

import av

from app.domain.errors import DependencyUnavailableError, UnreadableAudioError
from app.domain.transcript import AudioSegment, HeardAudio, format_clock

logger = logging.getLogger(__name__)

# Every turn gets this label: Whisper cannot tell who is speaking
SPEAKER = "Speaker"
# 8-bit weights: the fastest choice on a CPU, with little loss in accuracy
COMPUTE_TYPE = "int8"
# Greedy decoding: about twice as fast as the default beam of 5 on a CPU
BEAM_SIZE = 1
SENTENCE_ENDINGS = (".", "?", "!")


class SpokenWord(Protocol):
    @property
    def start(self) -> float: ...

    @property
    def word(self) -> str: ...


class SpeechSegment(Protocol):
    @property
    def start(self) -> float: ...

    @property
    def text(self) -> str: ...

    @property
    def words(self) -> Sequence[SpokenWord] | None: ...


class SpeechModel(Protocol):
    def transcribe(
        self, audio: BinaryIO, *, beam_size: int, vad_filter: bool, word_timestamps: bool
    ) -> tuple[Iterable[SpeechSegment], Any]: ...


def load_whisper(model_size: str, cache_dir: str | None) -> SpeechModel:
    """Load (and on first use, download) the model. Slow: a few seconds."""
    from faster_whisper import WhisperModel  # heavy import, only when first needed

    model: SpeechModel = WhisperModel(
        model_size, device="cpu", compute_type=COMPUTE_TYPE, download_root=cache_dir
    )
    return model


class WhisperTranscriber:
    def __init__(
        self,
        model_size: str,
        cache_dir: str | None = None,
        load: Callable[[str, str | None], SpeechModel] = load_whisper,
    ) -> None:
        self._model_size = model_size
        self._cache_dir = cache_dir
        self._load = load
        self._model: SpeechModel | None = None
        # One recording at a time: it uses every CPU core and a few hundred MB of memory
        self._lock = asyncio.Lock()

    @property
    def model_name(self) -> str:
        return f"whisper-{self._model_size}"

    async def transcribe(self, audio: bytes, mime_type: str) -> HeardAudio:
        """Raises UnreadableAudioError for a damaged file, DependencyUnavailableError if the
        model cannot be loaded.
        """
        async with self._lock:
            segments = await asyncio.to_thread(self._transcribe, audio)
        return HeardAudio(segments, self.model_name, speakers_separated=False)

    def _transcribe(self, audio: bytes) -> tuple[AudioSegment, ...]:
        model = self._loaded()
        try:
            segments, _info = model.transcribe(
                io.BytesIO(audio), beam_size=BEAM_SIZE, vad_filter=True, word_timestamps=True
            )
            # Decoding happens while the segments are read, so read them inside the try
            return tuple(
                AudioSegment(format_clock(start_s), SPEAKER, text)
                for start_s, text in sentences(segments)
            )
        except av.FFmpegError as error:
            raise UnreadableAudioError() from error

    def _loaded(self) -> SpeechModel:
        if self._model is None:
            try:
                self._model = self._load(self._model_size, self._cache_dir)
            except Exception as error:  # download or file problems; logged, then reported
                logger.warning("could not load %s", self.model_name, exc_info=True)
                raise DependencyUnavailableError(f"local speech model {self.model_name}") from error
        return self._model


def sentences(segments: Iterable[SpeechSegment]) -> list[tuple[float, str]]:
    """(start time, text) per sentence, from the words' own start times. A segment without
    word timings is kept whole.
    """
    found: list[tuple[float, str]] = []
    start_s: float | None = None
    words: list[str] = []
    for segment in segments:
        if not segment.words:
            found.append((segment.start, segment.text.strip()))
            continue
        for word in segment.words:
            if start_s is None:
                start_s = word.start
            words.append(word.word)
            if word.word.strip().endswith(SENTENCE_ENDINGS):
                found.append((start_s, "".join(words).strip()))
                start_s, words = None, []
    if start_s is not None:  # speech that ends without punctuation
        found.append((start_s, "".join(words).strip()))
    return [(start, text) for start, text in found if text]
