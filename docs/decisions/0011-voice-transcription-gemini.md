# 0011. Voice to transcript: Gemini audio, local Whisper fallback, reviewed by the user before upload

Status: Proposed    Date: 2026-12-08

> DRAFT written by the AI assistant from the decisions made in chat. The owner should review
> and rewrite the reasoning in their own words.

## Context

- Users want to upload a meeting recording, not only a transcript.
- Every answer cites **speaker + timestamp**, so a transcript without speakers is much less useful.
- The project must run at zero cost (ADR 0010). The machine has no GPU and 7.4 GB RAM.
- The local language model (`qwen2.5:3b`) reads text only; it cannot hear audio.

## Options

| Option | Pros | Cons |
|---|---|---|
| **Gemini audio** (free tier) | Already used (ADR 0010): no new dependency. Separates speakers and gives timestamps in one call. Fast | Free-tier quota (about 20 requests/day per model). Audio is sent to Google. Timestamps are approximate |
| Local Whisper (`faster-whisper`) | Free, offline, private, unlimited | No speaker separation (every line "Speaker"). New dependency + 150–500 MB model. Slow on CPU |
| Whisper + pyannote (diarization) | Offline with speakers | Heavy, needs a Hugging Face token, very slow on CPU |
| Hosted Whisper (e.g. Groq free tier) | Fast, free tier | No speakers; another key and another company receiving the audio |

## Decision

- `POST /transcriptions` sends the audio **inline** to Gemini (`TRANSCRIPTION_MODEL`) with a
  versioned prompt (`transcription_v1`) and a JSON schema: `segments[]` of `{start, speaker, text}`.
- The reply is never trusted as-is: speaker labels are cleaned, empty turns dropped, and clocks that
  are unreadable or go backwards are clamped, so the result always parses as a canonical transcript.
- **Nothing is stored.** The user reviews and edits the draft (e.g. renames "Speaker 1"), then uploads
  it as an ordinary `.txt`. Audio-made meetings go through exactly the same pipeline.
- A separate `TRANSCRIPTION_MODEL` setting, because free-tier quotas are counted per model.
- **Fallback: local `faster-whisper`, model `base`** (`WHISPER_MODEL`), when Gemini is unavailable
  (no key, quota used up, error). Chosen after the free quota ran out during the first test.
  It cannot tell voices apart, so every line is labelled `Speaker`, and the response says so
  (`speakers_separated: false`). Each **sentence** becomes its own line (from word timings), because
  Whisper's own segments often run across a change of speaker; the user then names the speaker of
  each line in the review step. 8-bit weights, greedy decoding and silence skipping (VAD) for speed.
- The Whisper model is built into the Docker image, like the embedding model (no runtime download).

## Consequences

- One Gemini request per recording; it shares nothing with the chat quota if another model is set.
- Whisper fallback: measured on the dev machine (CPU only), a 45 s, 3-speaker test recording took
  about 7 s with the model loaded (~6x real time), so roughly 2-3 minutes for 15 minutes of audio.
  One recording at a time; the request waits. The Docker image grows by about 145 MB.
- `faster-whisper` 1.2.1 does not work with PyAV 16+ (`metadata_errors` was removed), so `av` is
  pinned below 16 until faster-whisper is updated.
- Size limit 15 MB (`MAX_AUDIO_BYTES`): inline requests are limited in size. Longer recordings would
  need Gemini's Files API.
- The request is synchronous (often 10–60 s); the UI shows progress while waiting.
- Free-tier privacy (ADR 0010) applies to audio too: not for confidential meetings.
- `.m4a` is sent as `audio/mp4`; this is not yet confirmed against the live model.

## Validation

- Try real recordings (2–4 speakers, 5–15 minutes): are speakers kept apart and labelled consistently?
  Are timestamps within a few seconds?
- If speaker separation is often wrong, or the quota is too small in practice, revisit (a paid tier,
  or local speaker separation such as pyannote).
- If Whisper's waiting time is too long for real recordings, move transcription to a background job
  with progress polling.
