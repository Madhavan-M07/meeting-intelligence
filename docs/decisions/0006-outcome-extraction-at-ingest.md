# 0006. Outcome-based design: extract decisions and action items at ingest

Status: Accepted    Date: 2026-12-08

## Context

What users want from a meeting is its **outcomes**: what was decided, who owns what, and by when.
Answering "what are my action items?" with top-k chunk retrieval is unreliable. Action items are spread
across the meeting, so retrieval misses some (low recall), and the model then reports an incomplete list as if it were complete.

## Options

| Option | Pros | Cons |
|---|---|---|
| Query-time only (RAG for everything) | One pipeline | Incomplete lists; the same extraction work is repeated on every query |
| **Extract at ingest, store as structured records** | Complete lists, instant answers, enables UI (action-item board, decision log), measurable | One extra LLM pass per meeting; extraction errors persist until re-run |

## Decision

After indexing (once the meeting is `ready`), run one structured-output LLM pass over the full meeting.
The same call also writes the meeting summary and topics. It extracts:
- `Decision { text, made_by[], source_seqs[], start_s }`
- `ActionItem { task, owner (nullable), due_text (nullable, as said, e.g. "by Thursday"), source_seqs[], start_s, status }`

Every record must cite the utterances it came from. Records with no valid citation are dropped (a guardrail).
The `decisions` and `action_items` routes read these tables. Free-form questions still use RAG.

## Consequences

- One extra LLM call per meeting. It runs in the background after indexing, so questions can be asked
  while it is still running.
- Changing the extraction prompt requires re-running extraction. The prompt version is stored per meeting
  (`meetings.extraction_version`).

## Validation

Hand-label decisions and action items in the sample transcripts. Measure **precision, recall and F1**
(see 0007). Target **F1 ≥ 0.80**. Recall matters most: a missed action item is worse than an extra one the user can dismiss.
