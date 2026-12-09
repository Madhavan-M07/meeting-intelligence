# API contract (v1)

Two kinds of calls:
- **Part A — Frontend → Backend:** our REST + SSE API (8 product endpoints + 2 health checks).
- **Part B — Backend → AI:** 3 LLM calls (Gemini, falling back to a local Ollama model; ADR 0010) and the local embedding model.

The running backend serves the generated OpenAPI spec at `/openapi.json` and interactive docs at `/docs`.
**This document is the design; the generated spec is the source of truth for exact fields.**
The frontend's TypeScript types are generated from it (`npm run gen:api`, added in milestone 4).

---

# Part A — Frontend → Backend

Base path `/api/v1`. JSON unless stated otherwise.

## Summary

| # | Method | Path | Used by (screen) | Purpose |
|---|---|---|---|---|
| 1 | POST | `/meetings` | Meetings | Upload a transcript |
| 2 | GET | `/meetings` | Meetings | List meetings |
| 3 | GET | `/meetings/{id}` | Meeting detail | Meeting + summary + stats + decisions + action items + status (polled while processing) |
| 4 | GET | `/meetings/{id}/utterances` | Meeting detail | Transcript lines |
| 4b | POST | `/meetings/{id}/summary` | Dashboard | Write the summary again (e.g. after it failed) |
| 4c | DELETE | `/meetings/{id}` | Meeting detail | Delete a meeting and everything made from it |
| 5 | POST | `/chat` | Ask AI, Meeting detail | Ask a question; answer streams back over SSE and is saved |
| 6 | GET | `/conversations` | Memory | List saved conversations |
| 7 | GET | `/conversations/{id}` | Memory, Ask AI | One conversation with its messages and citations |
| 8 | DELETE | `/conversations/{id}` | Memory | Forget a conversation |
| – | GET | `/health`, `/health/ready` | Docker / load balancer | Liveness / readiness |
| 9 | POST | `/transcriptions` | Dashboard (upload) | Audio → draft canonical transcript (nothing stored) |

## Conventions

- **Versioning:** breaking changes go to `/api/v2`. Adding optional fields is not breaking.
- **IDs:** UUID strings. **Dates:** ISO 8601. **Transcript positions:** seconds from meeting start (`start_s`); the UI formats them as `HH:MM:SS`.
- **Pagination:** `?limit=` (default 50, max 200) and `?cursor=`. Responses are `{ "items": [...], "next_cursor": "..." | null }`.
- **Errors:** [RFC 9457 Problem Details](https://www.rfc-editor.org/rfc/rfc9457), `application/problem+json`:

```json
{
  "type": "https://meeting-intelligence/errors/transcript-format",
  "title": "Transcript format is invalid",
  "status": 422,
  "detail": "2 lines could not be parsed",
  "errors": [
    { "line": 14, "reason": "missing timestamp" },
    { "line": 30, "reason": "timestamp goes backwards" }
  ]
}
```

| Status | When |
|---|---|
| 400 | Malformed request |
| 404 | Resource not found |
| 409 | Asking about a meeting that is still `processing` |
| 413 | Upload larger than 5 MB (transcripts) or 15 MB (audio) |
| 415 | File type not `.txt` / `.vtt` (transcripts) or `.mp3` / `.wav` / `.m4a` (audio) |
| 422 | Validation failed (including transcript format errors with line numbers) |
| 429 | Rate limited (`Retry-After` header) |
| 502 / 503 | Upstream LLM error / dependency unavailable |

## Shared shapes

```ts
type Citation = {
  label: string;        // "S3": the marker that appears in the answer text as [S3]
  meeting_id: string;
  meeting_title: string;
  seq: number;          // utterance position; used for jump-to-line
  speaker: string;
  start_s: number;
  quote: string;        // the cited utterance text
};

type SourceRef = { seq: number; speaker: string; start_s: number };  // for decisions / action items
```

## 1. `POST /meetings`: upload

Request: `multipart/form-data`

| Field | Type | Required |
|---|---|---|
| `file` | `.txt` or `.vtt`, ≤ 5 MB | yes |
| `title` | string ≤ 200 | no (defaults to the file name) |
| `meeting_date` | `YYYY-MM-DD` | no |

The file is parsed **synchronously**, so format errors return `422` immediately and nothing is stored.
If parsing succeeds, utterances are saved and the slow work (extraction, chunking, embedding) runs in the background.

Response `202 Accepted`, with header `Location: /api/v1/meetings/{id}`:
```json
{
  "id": "3f1c…",
  "title": "Beta launch sync",
  "status": "processing",
  "utterance_count": 412,
  "speakers": ["Priya", "Bob", "Chen"],
  "duration_s": 2710.0
}
```
The UI polls `GET /meetings/{id}` every 2 s until `status` is `ready` or `failed`.

## 2. `GET /meetings?limit=&cursor=&q=`

`q` filters by title (case-insensitive, "contains"). Newest first. Response `200`:
```json
{
  "items": [{
    "id": "3f1c…",
    "title": "Beta launch sync",
    "meeting_date": "2026-12-01",
    "status": "ready",
    "error": null,
    "duration_s": 2710.0,
    "speakers": ["Priya", "Bob", "Chen"],
    "summary": "The team agreed to ship the beta on Friday. QA capacity is the main risk…",
    "summary_status": "ready",
    "conversation_count": 2,
    "decision_count": 4,
    "open_action_item_count": 3,
    "created_at": "2026-12-08T10:15:00Z"
  }],
  "next_cursor": null
}
```
`conversation_count` is the number of saved chats about the meeting (see §6, `meeting_id`).
Outcome counts are not in the list yet; `GET /meetings/{id}` (§3) has them.

## 3. `GET /meetings/{id}`

Response `200`:
```json
{
  "id": "3f1c…",
  "title": "Beta launch sync",
  "meeting_date": "2026-12-01",
  "source_filename": "beta-sync.vtt",
  "status": "ready",
  "error": null,
  "duration_s": 2710.0,
  "summary": "The team agreed to ship the beta on Friday. QA capacity is the main risk…",
  "summary_status": "ready",
  "topics": ["Beta launch date", "QA capacity", "Pricing page"],
  "speakers": [
    { "name": "Priya", "talk_time_s": 1105.0, "talk_time_pct": 40.8, "utterance_count": 160 },
    { "name": "Bob",   "talk_time_s": 920.0,  "talk_time_pct": 33.9, "utterance_count": 141 }
  ],
  "decision_count": 4,
  "open_action_item_count": 3,
  "decisions": [{
    "id": "d71a…",
    "text": "Ship the beta on Friday",
    "made_by": ["Priya", "Bob"],
    "sources": [{ "seq": 120, "speaker": "Priya", "start_s": 742.0 }]
  }],
  "action_items": [{
    "id": "a903…",
    "task": "Prepare the QA test plan",
    "owner": "Bob",
    "due_text": "by Thursday",
    "status": "open",
    "sources": [{ "seq": 131, "speaker": "Priya", "start_s": 790.0 }]
  }],
  "created_at": "2026-12-08T10:15:00Z"
}
```
While `processing`, `summary` is `null` and `topics`, `decisions` and `action_items` are empty.
The summary and topics are written after the meeting is `ready`, so questions can be asked meanwhile.
`summary_status` is `pending` (being written; poll), `ready`, or `failed` (no model answered, the reply had no
usable summary, or the server restarted while writing it; retry with 4b).
`decisions` and `action_items` (ADR 0006) are written in the same pass as the summary, in transcript order;
each cites its source lines (`sources`: seq, speaker, start). `due_text` is the deadline as said ("Thursday"),
not resolved to a date. Writing the summary again (4b) replaces them. Talk time counts an utterance without an end time as 0 s. When `failed`, `error` says why.

## 4b. `POST /meetings/{id}/summary`

No body. Writes the summary and topics again in the background. Response `202` with the meeting as in §3,
`summary_status: "pending"`; poll `GET /meetings/{id}`. If a summary is already being written, nothing new starts.
Unknown meeting → `404`; meeting not `ready` → `409` (`meeting-not-ready`).

## 4c. `DELETE /meetings/{id}`

No body. Deletes the meeting, its transcript lines, search chunks, summary, decisions and action items, and
the saved conversations limited to this one meeting. Conversations across several meetings (or all of them)
are kept; their old citations to this meeting no longer open. Response `204`; unknown meeting → `404`.
A meeting still being processed can be deleted: the background work then stops with a logged error.

## 4. `GET /meetings/{id}/utterances?from_seq=&limit=&q=`

`from_seq` lets the UI load the transcript around a cited line; pass `next_cursor` as `from_seq` for the next page.
`q` searches within the transcript (case-insensitive, "contains"). Unknown meeting → `404`.
```json
{
  "items": [
    { "seq": 120, "speaker": "Priya", "start_s": 742.0, "end_s": 746.5, "text": "Let's ship the beta on Friday." },
    { "seq": 121, "speaker": "Bob",   "start_s": 747.1, "end_s": 752.0, "text": "Agreed, but QA needs two more days." }
  ],
  "next_cursor": "122"
}
```

## 5. `POST /chat`: ask a question (SSE)

Request:
```json
{
  "question": "And what about Chen?",
  "conversation_id": "9b2e…",
  "meeting_ids": null
}
```
- `question`: 1–1000 characters (surrounding whitespace is ignored).
- `conversation_id` (optional): continue a saved conversation. Leave it out to start a new one; its id comes back
  in the `meta` event. The server keeps the conversation (episodic memory) and gives the router and the answer its
  last 6 messages (short-term memory), so follow-ups ("and what about Chen?") work. Unknown id → `404` before streaming.
- `meeting_ids` (optional, max 100): limit a **new** conversation to these meetings. `null` or missing searches all
  `ready` meetings. A follow-up keeps the scope its conversation started with.
- Invalid requests get `422` before any model is called.

Response `200`, `Content-Type: text/event-stream`. Events in order:

```
event: meta
data: {"conversation_id":"9b2e…","route":"speaker_specific","filters":{"speaker":"Bob"},"standalone_question":"What did Bob say about QA?","history_used":2}

event: token
data: {"text":"Bob said QA needs two more days "}

event: token
data: {"text":"before the beta [S2]."}

event: citations
data: {"citations":[{"label":"S2","meeting_id":"3f1c…","meeting_title":"Beta launch sync","seq":121,"speaker":"Bob","start_s":747.1,"quote":"Agreed, but QA needs two more days."}]}

event: done
data: {"answered":true,"trace_id":"6f0c…"}
```
`history_used` is how many earlier messages the models were given. The question and its answer (with citations)
are saved just before `done`, so after `done` the conversation can be continued. Nothing is saved if the answer
fails or the client disconnects mid-stream. `trace_id` identifies the query trace saved with the answer
(route, search hits, model, latency per stage, citation counts; see data-model.md, `query_traces`).

On failure (e.g. no model reachable: `503`), an `error` event carries a Problem Details object and the stream
ends. Failures before streaming starts (validation, unknown conversation) are normal HTTP error responses.

**How citations work:** the answer text contains markers like `[S2]`. The `citations` event maps each label to
its transcript line, and the UI turns every marker into a clickable chip. The backend removes any marker that does not
match a line it actually gave the model (guardrail): those markers never appear in `citations`, and the UI
shows no chip for them. Each line is labelled once even when two retrieved chunks share it.
`answered: false` means no valid citation: the meetings don't cover the question, and the text says so. If search
finds nothing at all, the model is not called and the fixed "not covered" answer is sent.
The `summary` route is still answered from search (see "What each route sends to B3").

## 6. Conversations (memory)

`GET /conversations?limit=&cursor=&q=&meeting_id=`: most recently active first; `q` filters by title (the first
question); `meeting_id` keeps the chats about that meeting (it is in their `scope_meeting_ids`).
```json
{
  "items": [{
    "id": "9b2e…",
    "title": "What did Bob say about QA?",
    "scope_meeting_ids": null,
    "message_count": 4,
    "created_at": "2026-12-08T10:15:00Z",
    "updated_at": "2026-12-08T10:17:00Z"
  }],
  "next_cursor": null
}
```
`scope_meeting_ids: null` means all meetings.

`GET /conversations/{id}`: the same fields plus `messages`, oldest first:
```json
{ "role": "assistant", "text": "Bob said QA needs two more days [S2].", "citations": [ /* Citation */ ],
  "answered": true, "created_at": "2026-12-08T10:15:04Z" }
```
User messages have `citations: []` and `answered: null`.

`DELETE /conversations/{id}` → `204`: forgets the conversation and its messages. Unknown id → `404`.

## 9. `POST /transcriptions`: voice → draft transcript (ADR 0011)

`multipart/form-data` with `file`: `.mp3`, `.wav` or `.m4a`, at most 15 MB (`MAX_AUDIO_BYTES`).
Synchronous: the response comes when the model has listened to the recording (Gemini: often 10–60 s).
**Nothing is stored.** The user reviews the draft (e.g. renames `Speaker 1`), then uploads it with
`POST /meetings` like any `.txt` transcript.

Gemini is tried first. If it is unavailable (no key, quota used up, error), the local Whisper model
transcribes it instead: `model: "whisper-base"`, `speakers_separated: false`, one line per sentence,
every line labelled `Speaker`. On a CPU this takes about 1 minute per 5–10 minutes of audio.

`200`:
```json
{ "transcript": "[00:00:01] Speaker 1: Let's ship on Friday.\n[00:00:09] Speaker 2: QA needs two more days.\n",
  "speakers": ["Speaker 1", "Speaker 2"], "line_count": 2, "duration_s": 9.0,
  "model": "gemini-3.5-flash", "speakers_separated": true }
```

| Status | When |
|---|---|
| 413 | Audio larger than `MAX_AUDIO_BYTES` |
| 415 | Not `.mp3` / `.wav` / `.m4a` |
| 422 `no-speech` | The model heard no speech (or the file is empty) |
| 422 `unreadable-audio` | The file cannot be decoded (damaged, or not really audio) |
| 503 | No transcriber can do it: Gemini unavailable and Whisper disabled (`WHISPER_MODEL=`) or not loadable |

## Health

- `GET /health` → `200 {"status":"ok"}` (process is alive)
- `GET /health/ready` → `200 {"status":"ready","checks":{"db":"ok","embedder":"ok"}}` or `503` with the failing check

---

# Part B — Backend → AI

All model access goes through `app/ai/`. Nothing else imports `google.genai` or `fastembed` or calls Ollama.

## Internal interfaces (`app/ai/`)

```python
class LLMClient(Protocol):
    async def structured(self, *, model: str, system: str, messages: list[dict],
                         schema: type[BaseModel], effort: str) -> BaseModel: ...
    def stream(self, *, model: str, system: str, messages: list[dict],
               effort: str) -> AsyncIterator[str]: ...

class Embedder(Protocol):
    model_name: str
    dimensions: int
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...
```

## The AI calls

| # | Call | When | Model | Input | Output |
|---|---|---|---|---|---|
| B1 | **Outcome extraction** | Once per meeting, background job | LLM, JSON schema | Full transcript, each line labelled `[seq] (HH:MM:SS) Speaker: text` | `summary`, `topics[]`, `decisions[]`, `action_items[]`, each with `source_seqs` |
| B2 | **Route + rewrite** | Every question | LLM, JSON schema | Question + last 3 turns of the conversation + known speaker names | `route`, `filters {speaker?, meeting_ids?}`, `standalone_question` |
| B3 | **Answer** | Every question | LLM, streamed | Route-specific system prompt + context lines labelled `[S1]…[Sn]` + standalone question | Answer text with `[Sn]` markers, or the "not discussed" answer |
| T1 | **Transcribe audio** | `POST /transcriptions` | Gemini (`TRANSCRIPTION_MODEL`), JSON schema; fallback local `faster-whisper` (`WHISPER_MODEL`) | The audio file | `segments[]` of `{start "MM:SS", speaker, text}` → canonical lines (Whisper: one per sentence, speaker `Speaker`) |
| E1 | **Embed chunks** | Ingest | local `bge-small-en-v1.5` | Chunk header + text | 384-dim vectors |
| E2 | **Embed query** | Every question (routes that use search) | local `bge-small-en-v1.5` | `standalone_question` | 384-dim vector |

**Per uploaded meeting:** 1 LLM call (B1) + local embeddings.
**Per question:** 2 LLM calls (B2 + B3) + 1 local embedding + 2 SQL searches.
All of it is free: Gemini free tier (rate-limited) or the local model.
Offline only: an LLM judge for evals (ADR 0007). It is never called by the product.

### B1 output schema
```json
{
  "summary": "string, 3-5 sentences",
  "topics": ["string"],
  "decisions": [{ "text": "string", "made_by": ["string"], "source_seqs": [120] }],
  "action_items": [{ "task": "string", "owner": "string|null", "due_text": "string|null", "source_seqs": [131] }]
}
```
Items whose `source_seqs` are empty or point outside the transcript are dropped (guardrail).

Implemented in `ai/summarizer.py`, prompt `summary_v2` (stored as the meeting's `extraction_version`). Input is the
transcript as `[seq] (HH:MM:SS) Speaker: text` lines, cut at 24,000 characters (the local model's context). The reply is
trimmed and capped (summary ≤ 800 characters, ≤ 5 de-duplicated topics, ≤ 30 decisions and 30 action items); an empty
summary counts as failed. Names in `made_by` and `owner` are kept only if they are speakers of the meeting
(an unknown owner becomes `null`).

### B2 output schema
```json
{
  "route": "factual_qa | summary | decisions | action_items | speaker_specific",
  "filters": { "speaker": "string|null" },
  "standalone_question": "string"
}
```
`standalone_question` resolves follow-ups ("and what about Chen?" → "What did Chen say about QA?"),
so retrieval works on full meaning. This is how conversation context is handled without sending the whole chat history.

### What each route sends to B3
| Route | Context given to the model |
|---|---|
| `factual_qa`, `speaker_specific` | Hybrid search + RRF top 5–8 chunks (with speaker filter if set) |
| `decisions`, `action_items` | The source lines of every stored decision / action item in scope (with a speaker: only theirs: action items they own, decisions they made), merged with the hybrid search hits, as above, so a missed or weakly cited outcome still has its discussion in view. Each line appears once. No stored outcome matches (e.g. a meeting processed before extraction) → the search hits alone |
| `summary` (one meeting) | Stored summary + full transcript |
| `summary` (many meetings) | Stored summaries of each meeting in scope |

The `summary` routes still use hybrid search for now; the rows above are the plan.
