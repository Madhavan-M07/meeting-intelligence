"""Response shape of `POST /api/v1/transcriptions`. See docs/api.md, section 9."""

from pydantic import BaseModel, Field

from app.domain.transcript import TranscribedAudio


class TranscriptionResponse(BaseModel):
    transcript: str = Field(description="Draft in the canonical format: `[HH:MM:SS] Speaker: text`")
    speakers: list[str] = Field(description="Speaker labels in order of first appearance")
    line_count: int
    duration_s: float = Field(description="Start time of the last line, in seconds")
    model: str = Field(
        description="Which model transcribed it, e.g. a Gemini model or whisper-base"
    )
    speakers_separated: bool = Field(
        description="False when the model cannot tell voices apart: every line says `Speaker`"
    )

    @classmethod
    def from_transcribed(cls, audio: TranscribedAudio) -> "TranscriptionResponse":
        return cls(
            transcript=audio.text,
            speakers=audio.speakers,
            line_count=audio.line_count,
            duration_s=audio.duration_s,
            model=audio.model,
            speakers_separated=audio.speakers_separated,
        )
