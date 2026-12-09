# 0011. Voice to transcript: Gemini audio, local Whisper fallback, reviewed by the user before upload

Status: Proposed    Date: 2026-12-08

## Context

- After a meeting, people often have a recording, not a transcript. Without voice upload they would need
  another tool first.
- Every answer cites **speaker + timestamp**, so a transcript without speakers is much less useful.
- The project runs at zero cost (ADR 0010), on a machine with no GPU and 7.4 GB RAM.
- The local language model (`qwen2.5:3b`) reads text only; it cannot hear audio.

## Options

| Option | Pros | Cons |
|---|---|---|
| **Gemini audio** (free tier) | Already in the project (ADR 0010), so no new dependency. Speakers and timestamps in one call. Fast | Free-tier quota (about 20 requests/day per model). Audio goes to Google. Timestamps are approximate. Speakers are the model's judgement, not acoustic speaker detection |
| Local Whisper (`faster-whisper`) | Free, offline, private, no limit | Cannot tell voices apart (every line "Speaker"). New dependency and a 150–500 MB model. Slow on CPU |
| Whisper + pyannote (diarization) | Offline, with real speaker detection | Heavy, needs a Hugging Face token, very slow on CPU |
| Hosted Whisper (e.g. Groq free tier) | Fast, free tier | No speakers; another key and another company receiving the audio |

## Decision

- `POST /transcriptions` sends the audio **inline** to Gemini (`TRANSCRIPTION_MODEL`) with a versioned
  prompt (`transcription_v1`) and a JSON schema: `segments[]` of `{start, speaker, text}`.
- The reply is not trusted as-is: speaker labels are cleaned, empty turns dropped, and clocks that are
  unreadable or go backwards are fixed, so the result always parses as a normal transcript.
- **Nothing is stored.** The user reviews the draft, fixes words and names the speakers (e.g. "Speaker 1"
  → "Aisha"), then uploads it as an ordinary `.txt`. From there it goes through exactly the same
  pipeline as a typed transcript, so there is only one ingestion path to build, test and evaluate.
- The review step matters because a wrong speaker label, once indexed, would end up in every citation
  that uses it. It is cheaper to fix it before upload.
- **Fallback: local `faster-whisper`, model `base`** (`WHISPER_MODEL`), when Gemini is unavailable (no
  key, quota used up, error). I added it after the free quota ran out during the first test. It cannot
  tell voices apart, so every line is `Speaker` and the response says `speakers_separated: false`. Each
  **sentence** becomes its own line (from word timings), because Whisper's own segments often run across
  a change of speaker; the user then names the speaker of each line in the review. 8-bit weights, greedy
  decoding and silence skipping (VAD) keep it fast enough on CPU.
- **No diarization model for now.** pyannote is too heavy and slow for a CPU-only, zero-cost setup and
  needs a Hugging Face token. The fallback runs rarely, and the user reviews every draft anyway.
- A separate `TRANSCRIPTION_MODEL` setting, because free-tier quotas are counted per model.
- The Whisper model is built into the Docker image, like the embedding model (no download at runtime).

## Consequences

- One Gemini request per recording; it does not use the chat quota if a different model is set.
- Whisper fallback, measured on the dev machine (CPU only): a 45 s, 3-speaker recording took about 7 s
  with the model loaded (~6x real time), so roughly 2–3 minutes for 15 minutes of audio. One recording
  at a time; the request waits. The Docker image grows by about 145 MB.
- In the fallback, labelling every line by hand is slow for long meetings. Acceptable only because the
  fallback is rare.
- `faster-whisper` 1.2.1 does not work with PyAV 16+ (`metadata_errors` was removed), so `av` is pinned
  below 16 until faster-whisper is updated.
- Size limit 15 MB (`MAX_AUDIO_BYTES`), because inline requests are limited in size. Longer recordings
  would need Gemini's Files API.
- The request is synchronous (often 10–60 s); the UI shows progress while waiting.
- Free-tier privacy (ADR 0010) applies to audio too: not for confidential meetings.
- `.m4a` is sent as `audio/mp4`; not yet confirmed against the live model.

## Validation

- Try real recordings (2–4 speakers, 5–15 minutes): does each person keep one label throughout, are
  speaker changes in the right place, and are timestamps within a few seconds? Record the results here.
- Add lightweight CPU diarization to the fallback (a small ONNX speaker model, no token needed) if
  Gemini's speaker separation is often wrong, if the fallback becomes the main path (e.g. audio must
  not leave the server), or if recordings get long enough that labelling by hand is unrealistic.
- If the quota is too small in practice, use a paid tier. If Whisper's waiting time is too long, move
  transcription to a background job with progress polling.
