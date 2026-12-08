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

After parsing, run one structured-output LLM pass over the full meeting to extract:
- `Decision { text, made_by[], utterance_ids[], timestamp }`
- `ActionItem { task, owner, due (nullable), utterance_ids[], timestamp, status }`

Every record must cite the utterances it came from. Records with no valid citation are dropped (a guardrail).
The `decisions` and `action_items` routes read these tables. Free-form questions still use RAG.

## Consequences

- Ingest becomes slower by one LLM call per meeting. This is acceptable and can run as a background job.
- Changing the extraction prompt requires re-running extraction. Store the prompt version on each record.

## Validation

Hand-label decisions and action items in the sample transcripts. Measure **precision, recall and F1**
(see 0007). Target **F1 ≥ 0.80**. Recall matters most: a missed action item is worse than an extra one the user can dismiss.
