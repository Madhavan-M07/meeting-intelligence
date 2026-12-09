# 0001. Chunking strategy: speaker-turn windows

Status: Proposed (confirm with chunk-size sweep)    Date: 2026-12-08

## Context

Transcripts are dialogue, not prose. A single utterance is often too small to carry meaning
("Agreed.", "Let's do that."). The meaning sits in an exchange: a question, its answer and the
follow-up. Every answer must cite speaker + timestamp, so chunks must keep exact speaker and time boundaries.

Rough sizing: speech runs at ~130–160 words/min, about 200 tokens per minute of meeting.

## Options

| Option | Pros | Cons |
|---|---|---|
| Fixed size by characters/tokens | Trivial to build | Cuts mid-utterance, splits Q from A, loses clean speaker/time boundaries |
| One chunk per utterance | Exact citations | Tiny chunks embed poorly; "Agreed." matches nothing useful; context is lost |
| **Window of consecutive speaker turns** | Keeps exchanges together, clean boundaries, easy to cite | Window size needs tuning |
| Semantic/topic segmentation (split where embedding similarity drops) | Chunks follow topics | More moving parts and harder to debug; a later improvement |

## Decision

- Group consecutive whole utterances until ~**150 tokens** (about one minute of talk, roughly one question-and-answer exchange).
- Never split inside an utterance. An utterance longer than the limit becomes its own chunk.
- **Overlap of 1 utterance** between windows, so a question at the end of one chunk is also next to its answer in the following chunk.
- Prepend a **context header** to the embedded text (not to the stored display text):
  `Meeting: <title> | <date> | Speakers: Alice, Bob | 00:12:10–00:14:02`.
  This lets speaker-specific and meeting-specific queries match even when the text never uses the name.
- Store metadata per chunk: `meeting_id`, the utterance range `first_seq`–`last_seq`, `speakers[]`,
  `start_s`, `end_s`, and the `embedding_model` used. Citations point at utterances, so the UI can jump
  to the exact line.

## Consequences

- Duplicate text from the overlap (~10–15% more vectors). Acceptable at this size.
- Retrieval results can contain near-duplicate neighbouring chunks. Deduplicate by utterance (`seq`) before building the prompt, so each line appears once.

## Validation

Sweep window size **150 (current) / 250 / 400 tokens** × overlap **0 / 1 utterance** on the eval set (see 0007).
Pick the setting with the best **recall@5**, using precision@5 to break ties. Record the results table here.
