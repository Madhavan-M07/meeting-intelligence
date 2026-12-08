from fastapi.testclient import TestClient

from app.api.deps import get_meeting_processor, get_meeting_repository, get_transcriber
from app.config import Settings
from app.domain.errors import UnreadableAudioError
from app.domain.transcript import AudioSegment, HeardAudio
from app.main import create_app
from tests.fakes import FakeEmbedder, FakeMeetingRepository, FakeProcessor, FakeTranscriber

URL = "/api/v1/transcriptions"
TURNS = [
    AudioSegment("00:01", "Speaker 1", "Let's ship on Friday."),
    AudioSegment("00:09", "Speaker 2", "QA needs two more days."),
]


def client_with(transcriber: FakeTranscriber | None, max_audio_bytes: int = 1024) -> TestClient:
    app = create_app(Settings(app_env="test", max_audio_bytes=max_audio_bytes), FakeEmbedder())
    app.dependency_overrides[get_transcriber] = lambda: transcriber
    return TestClient(app)


def test_audio_becomes_a_draft_transcript() -> None:
    transcriber = FakeTranscriber(TURNS)

    response = client_with(transcriber).post(
        URL, files={"file": ("standup.MP3", b"ID3-audio", "audio/mpeg")}
    )

    assert response.status_code == 200
    assert response.json() == {
        "transcript": (
            "[00:00:01] Speaker 1: Let's ship on Friday.\n"
            "[00:00:09] Speaker 2: QA needs two more days.\n"
        ),
        "speakers": ["Speaker 1", "Speaker 2"],
        "line_count": 2,
        "duration_s": 9.0,
        "model": "fake-transcriber",
        "speakers_separated": True,
    }
    assert transcriber.calls == [(b"ID3-audio", "audio/mp3")]


def test_the_draft_can_be_uploaded_as_a_meeting() -> None:
    draft = client_with(FakeTranscriber(TURNS)).post(
        URL, files={"file": ("a.wav", b"RIFF", "audio/wav")}
    )
    edited = draft.json()["transcript"].replace("Speaker 1", "Priya")
    app = create_app(Settings(app_env="test"), FakeEmbedder())
    app.dependency_overrides[get_meeting_repository] = lambda: FakeMeetingRepository()
    app.dependency_overrides[get_meeting_processor] = lambda: FakeProcessor()

    response = TestClient(app).post(
        "/api/v1/meetings", files={"file": ("a.txt", edited.encode(), "text/plain")}
    )

    assert response.status_code == 202
    assert response.json()["speakers"] == ["Priya", "Speaker 2"]


def test_wrong_file_type_returns_415() -> None:
    response = client_with(FakeTranscriber(TURNS)).post(
        URL, files={"file": ("notes.txt", b"hello", "text/plain")}
    )

    assert response.status_code == 415
    assert ".m4a" in response.json()["detail"]


def test_too_large_audio_returns_413_and_is_not_sent() -> None:
    transcriber = FakeTranscriber(TURNS)

    response = client_with(transcriber, max_audio_bytes=4).post(
        URL, files={"file": ("a.mp3", b"12345", "audio/mpeg")}
    )

    assert response.status_code == 413
    assert transcriber.calls == []


def test_silence_returns_422_no_speech() -> None:
    response = client_with(FakeTranscriber([])).post(
        URL, files={"file": ("a.m4a", b"audio", "audio/mp4")}
    )

    assert response.status_code == 422
    assert response.json()["type"].endswith("/no-speech")


def test_without_a_gemini_key_transcription_is_unavailable() -> None:
    response = client_with(None).post(URL, files={"file": ("a.mp3", b"audio", "audio/mpeg")})

    assert response.status_code == 503
    assert "GEMINI_API_KEY" in response.json()["detail"]


def test_a_failing_model_returns_503() -> None:
    response = client_with(FakeTranscriber(fail=True)).post(
        URL, files={"file": ("a.mp3", b"audio", "audio/mpeg")}
    )

    assert response.status_code == 503


def test_says_when_the_speakers_could_not_be_told_apart() -> None:
    whisper = FakeTranscriber(
        [AudioSegment("00:01", "Speaker", "Hi.")], model="whisper-base", speakers_separated=False
    )

    response = client_with(whisper).post(URL, files={"file": ("a.wav", b"RIFF", "audio/wav")})

    assert response.json()["model"] == "whisper-base"
    assert response.json()["speakers_separated"] is False


def test_a_damaged_audio_file_returns_422() -> None:
    class Damaged(FakeTranscriber):
        async def transcribe(self, audio: bytes, mime_type: str) -> HeardAudio:
            raise UnreadableAudioError()

    response = client_with(Damaged()).post(URL, files={"file": ("a.mp3", b"x", "audio/mpeg")})

    assert response.status_code == 422
    assert response.json()["type"].endswith("/unreadable-audio")
