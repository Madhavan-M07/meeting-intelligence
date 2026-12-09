# Meeting Intelligence

Upload meeting transcripts and ask questions about discussions, decisions and action items.
Every answer is grounded in the transcripts and cites **who said it and when**. Click a citation to jump to that line.

What you can do:

- **Upload** a transcript as `.txt` (speaker labels + timestamps) or WebVTT `.vtt`, or record or upload **audio**
  (`.mp3`, `.wav`, `.m4a`). Audio becomes a draft transcript that you review before uploading.
- **Read a briefing** for each meeting: summary, topics, talk time per speaker, decisions and action items.
  Each one links to the lines it came from.
- **Ask questions** about one meeting or across all of them. Answers stream in, cite speaker + timestamp,
  and say so when the transcripts don't cover the question.
- **Continue conversations** later: follow-up questions understand "he", "that" and so on, and every chat is
  saved under **Memory**.

**Live demo:** https://meeting-intelligence-web-zx2m.onrender.com · API docs: https://meeting-intelligence-api-c15g.onrender.com/docs

Free hosting, so:
- the first visit after a quiet spell takes about a minute while the backend wakes up;
- answers stop for the day once the Gemini free quota is used up;
- there is no login, so anyone with the link sees every uploaded meeting. Upload only sample or non-sensitive transcripts.

**Known gaps** (deliberately not built yet; plans in [section h](#h-what-id-do-differently-with-more-time)):
- **No API protection:** no login and no rate limit, so anyone with the URL can upload, read and delete
  meetings. CORS only stops other websites, not scripts.
- **No PII detection or masking:** emails, phone numbers and other personal data in a transcript are stored,
  embedded and sent to the model as they are.
- **Gemini free tier:** Google may use prompts sent on the free tier to improve its products, so confidential
  meetings need the paid API or the local model only.

> **Status:** the core flow works end to end. See [Progress](#progress) and [Eval results](#eval-results).

**Contents:**
[a. Setup](#a-setup) ·
[b. Architecture](#b-architecture-overview) ·
[c. Production and scaling](#c-productionizing-and-scaling-on-a-hyperscaler) ·
[d. RAG / LLM approach](#d-rag--llm-approach-and-decisions) ·
[e. Key decisions](#e-key-technical-decisions-and-why) ·
[f. Engineering standards](#f-engineering-standards) ·
[g. AI tools](#g-how-i-used-ai-tools) ·
[h. With more time](#h-what-id-do-differently-with-more-time)

---

## a. Setup

### 1. Prerequisites

| You need | Why |
|---|---|
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) (or Docker Engine + Compose v2) | Runs the database, backend and frontend |
| **One** language model, see step 3 | Answers, summaries, decisions and action items |

Ports 5173, 8000 and 5432 must be free. If you already run Postgres locally, stop it first.

### 2. Clone and start

```bash
git clone https://github.com/Madhavan-M07/meeting-intelligence.git
cd meeting-intelligence
cp .env.example .env        # then add a model in step 3
docker compose up --build   # first build takes a few minutes: it bakes the embedding and speech models into the image
```

| Open | URL |
|---|---|
| The app | http://localhost:5173 |
| API | http://localhost:8000 |
| Interactive API docs (OpenAPI) | http://localhost:8000/docs |

Database migrations run automatically when the backend starts.

### 3. Choose a language model (both are free)

The app tries **Gemini first, then a local Ollama model**. You need at least one.

| Option | How | Notes |
|---|---|---|
| **Gemini** (recommended) | Create a key at https://aistudio.google.com ("Get API key"), set `GEMINI_API_KEY=` in `.env`, then `docker compose up -d backend` | Fast and good quality. The free tier has small per-minute and per-day limits. On the free tier, Google may use prompts to improve its products. |
| **Ollama** (offline) | Install [Ollama](https://ollama.com), run `ollama pull qwen2.5:3b`, keep Ollama running | Not part of Docker Compose: the backend reaches Ollama on your machine via `host.docker.internal`. Slower, and answers are weaker than Gemini's. |

With both set up, a Gemini error (for example HTTP 429, quota used up) falls back to Ollama, and Gemini is
skipped for 60 seconds.

Without any model, uploading, indexing and transcript search still work, because embeddings run locally.
Summaries show **"The AI model was busy or unavailable"** with a **Write summary** button to retry,
and questions return *Service unavailable*.

### 4. Try it

1. Open http://localhost:5173 and upload a file from [data/sample-transcripts/](data/sample-transcripts/).
2. Wait for **Ready**: indexing takes seconds, the summary up to a minute.
3. Ask, for example, *"Does the beta ship on Friday?"* or *"Who owns the follow-ups?"*, then click a citation.
4. To see validation, upload [invalid/broken-example.txt](data/sample-transcripts/invalid/broken-example.txt):
   it is rejected with the line number of each problem.

Transcript format (`.txt`):

```
[00:01:23] Alice: We should ship the beta on Friday.
[00:01:31] Bob: Agreed, but QA needs two more days.
```

`[HH:MM:SS]` or `[MM:SS]`, then the speaker, a colon, and the text. In WebVTT files the speaker comes from a
voice tag (`<v Alice>`, as Teams and Meet export) or a `Alice:` prefix (as Zoom exports).
Full rules: [docs/product-spec.md](docs/product-spec.md). Limits: 5 MB per transcript, 15 MB per audio file.

### Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Answers say *Service unavailable*, summaries fail | No model reachable. Add `GEMINI_API_KEY` to `.env` and run `docker compose up -d backend`, or start Ollama with `qwen2.5:3b` pulled. |
| Answers slow down for a while, backend log says `gemini … HTTP 429` | Gemini free-tier quota used up; Ollama is used meanwhile. Wait, or use another key. |
| HTTP 500 right after pulling new code, log says `relation … does not exist` | The new code needs a migration the running backend hasn't applied. Run `docker compose restart backend`; it migrates on start. |
| A meeting uploaded before decisions and action items existed shows none | Write its summary again: `POST /api/v1/meetings/{id}/summary` (for example from http://localhost:8000/docs). |
| `port is already allocated` | Another process uses 5173, 8000 or 5432. Stop it, or change the left-hand port in `docker-compose.yml`. |
| Frontend doesn't pick up code changes on Windows | Already handled with polling (`VITE_USE_POLLING`); if it still happens, `docker compose restart frontend`. |
| Start from an empty database | `docker compose down -v` (deletes all meetings), then `docker compose up`. |

### Run the apps without Docker (development)

Needs [uv](https://docs.astral.sh/uv/) and Node 22+. Postgres still runs in Docker.

```bash
docker compose up -d db

# Backend: http://localhost:8000
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:create_app --factory --reload

# Frontend, in a second terminal: http://localhost:5173 (proxies /api to the backend)
cd frontend
npm ci
npm run dev
```

### Tests and checks (the same ones CI runs)

```bash
cd backend  && uv run ruff format --check . && uv run ruff check . && uv run mypy app tests && uv run pytest
cd frontend && npm run format:check && npm run lint && npm run typecheck && npm test && npm run build
```

- Tests never call a real model: language models, embeddings and repositories are replaced by fakes.
- Integration tests use a separate `meetings_test` database, created and migrated automatically. They are
  skipped when Postgres isn't running (`docker compose up -d db`); CI sets `REQUIRE_DB=1` so they fail instead.
- Optional git hooks with the same checks: `cd backend && uv run pre-commit install`.

### Evals

```bash
cd backend
uv run python -m evals.run --retrieval-only   # search quality only: no model calls, no quota used
uv run python -m evals.run                    # everything, with real models (uses free-tier quota)
uv run python -m evals.run --help             # other options
```

Evals use their own `meetings_eval` database, so your meetings are never touched. Results are written to
`backend/evals/results/` (not committed).

### Deploy for free

Render (backend + frontend) and Neon (Postgres with pgvector), described in `render.yaml`:
step-by-step guide in [docs/deployment.md](docs/deployment.md). Running now at
https://meeting-intelligence-web-zx2m.onrender.com.

---

## b. Architecture overview

```mermaid
flowchart LR
    UI["Frontend<br/>React + Vite"] -- "REST + SSE" --> API["Backend<br/>FastAPI"]
    API --> SVC["Services"]
    SVC --> RET["Retrieval<br/>vector + full-text + RRF"]
    SVC --> AI["AI layer<br/>LLMs · embeddings · speech"]
    RET --> PG[("Postgres<br/>pgvector + tsvector")]
    SVC --> PG
    AI --> GEMINI["Gemini API (free tier)"]
    AI -. fallback .-> OLLAMA["Ollama (local)"]
```

### What happens

**Upload:** the transcript is parsed and validated straight away; errors come back as 422 with line numbers.
Its lines are stored and the API answers `202 processing`. In the background, the transcript is chunked into
speaker-turn windows, embedded locally and indexed, and the meeting is marked **ready**. The language model
then writes the summary and pulls out decisions and action items, each linked to the lines it came from.

**Ask:**
1. The language model routes the question (search, one speaker, summary, decisions, action items) and pulls
   out filters such as a speaker or a date.
2. Context is gathered: hybrid search (vector + full-text, Reciprocal Rank Fusion), plus stored outcomes for
   decision and action-item questions, or the whole transcript for a one-meeting summary.
3. The answer streams back over Server-Sent Events.
4. Citations are checked against the context, and invalid ones are removed.
5. The exchange and a trace (route, search hits and scores, model, time per stage) are saved.

### Backend layers

`api → services → {ingestion, retrieval, ai, db} → domain`. Dependencies only point that way.

| Folder | Responsibility |
|---|---|
| `api/` | HTTP only: routes, request/response schemas, dependency wiring, errors as RFC 9457 problem responses |
| `services/` | Use cases (upload, processing, chat, meetings, conversations, transcription). They depend on `Protocol` interfaces in `services/ports.py`, not on concrete clients. |
| `ingestion/` | Pure parsers (`.txt`, `.vtt`) and the chunker |
| `retrieval/` | Hybrid search, RRF, de-duplication, filters |
| `ai/` | The only code that talks to Gemini, Ollama, fastembed or faster-whisper; prompts are versioned files in `ai/prompts/` |
| `db/` | The only code with SQL: ORM models, repositories, unit of work, Alembic migrations |
| `domain/` | Plain data types and rules; imports nothing else from the app |
| `observability/` | Log setup and query traces |

### Frontend

Pages in `app/`, one folder per feature in `features/` (meetings, transcript, chat, outcomes), shared UI in
`components/`. Only `api/client.ts` calls `fetch`; its types are generated from the backend's OpenAPI schema
(`npm run gen:api` while the backend runs). Server state lives in TanStack Query.

Pages: **Dashboard** (one meeting's briefing + chat), **Meetings** (list + upload), **Meeting** (transcript +
chat side by side), **Ask AI** (across meetings), **Memory** (saved conversations, people).

### API

| Method | Path | Does |
|---|---|---|
| `POST` | `/api/v1/meetings` | Upload a transcript (`multipart/form-data`: `file`, optional `title`, `meeting_date`) → `202` |
| `GET` | `/api/v1/meetings` | Meetings, newest first (title search, paging) |
| `GET` | `/api/v1/meetings/{id}` | One meeting: status, summary, speakers, decisions, action items |
| `GET` | `/api/v1/meetings/{id}/utterances` | The transcript lines (text search, paging) |
| `POST` | `/api/v1/meetings/{id}/summary` | Write the summary again → `202` |
| `DELETE` | `/api/v1/meetings/{id}` | Delete a meeting with its transcript, index, outcomes and the chats about only it → `204` |
| `POST` | `/api/v1/chat` | Ask a question; the answer streams as SSE (`meta`, `token`, `citations`, `done`, `error`) |
| `GET` | `/api/v1/conversations` | Saved conversations |
| `GET` / `DELETE` | `/api/v1/conversations/{id}` | One conversation with its messages / forget it |
| `POST` | `/api/v1/transcriptions` | Audio → draft transcript |
| `GET` | `/health`, `/health/ready` | Liveness; readiness (checks the database) |

Request and response shapes, events and errors: [docs/api.md](docs/api.md).

### Tech stack

| Layer | Choice |
|---|---|
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async) + Alembic, uv |
| Database | PostgreSQL 16 + pgvector (HNSW index) + full-text search (`tsvector`) |
| Language models | `gemini-3.5-flash` via the `google-genai` SDK; fallback `qwen2.5:3b` via Ollama's HTTP API |
| Embeddings | `BAAI/bge-small-en-v1.5` (384 dimensions), local via fastembed |
| Speech to text | Gemini; fallback faster-whisper `base` (local) |
| Frontend | React 19, Vite, TypeScript (strict), TanStack Query, React Router |
| Quality | ruff, mypy `--strict`, pytest · oxlint, Prettier, `tsc` strict, Vitest · pre-commit, GitHub Actions |
| Infra | Docker Compose (`db`, `backend`, `frontend`); Render + Neon for the free deployment |

### More documentation

| Document | What's in it |
|---|---|
| [docs/product-spec.md](docs/product-spec.md) | Input formats, outputs, screens |
| [docs/architecture.md](docs/architecture.md) | Layers, dependency rule, frontend structure, main flows |
| [docs/api.md](docs/api.md) | Every endpoint; the language-model calls and embeddings |
| [docs/data-model.md](docs/data-model.md) | Database schema |
| [docs/decisions/](docs/decisions/README.md) | Architecture Decision Records: why each choice was made |
| [docs/engineering-standards.md](docs/engineering-standards.md) | Code, testing, git and documentation rules |
| [docs/deployment.md](docs/deployment.md) | Free deployment on Render + Neon |
| [CLAUDE.md](CLAUDE.md) | Instructions for AI coding assistants working in this repo |

---

## c. Productionizing and scaling on a hyperscaler

Today it runs on free tiers (Render + Neon + Gemini free). On a hyperscaler I would use **GCP**: the app already
uses Gemini, and Vertex AI gives the same models on a paid tier where prompts are not used for training.

**Hosting**

| Part | Today | On GCP |
|---|---|---|
| API | Render web service, 1 instance, sleeps | **Cloud Run**, min 1 instance, autoscaling on concurrency |
| Background work | FastAPI `BackgroundTasks` inside the API process | **Cloud Tasks** (or Pub/Sub) + a separate **Cloud Run worker** for indexing and extraction |
| Database | Neon Postgres + pgvector | **Cloud SQL for PostgreSQL** (pgvector supported), HA, point-in-time recovery; AlloyDB if vector search outgrows it |
| Audio uploads | Sent straight to the API | **Cloud Storage**, uploaded with signed URLs, deleted after transcription |
| Frontend | Render static site | **Cloud Storage + Cloud CDN** (or Firebase Hosting) |
| Models | Gemini free tier, Ollama fallback locally | **Vertex AI Gemini** (paid, quotas raised); keep the fallback chain for outages |
| Secrets | Render env vars | **Secret Manager** |

**What has to change in the code first**
- **Auth and tenancy:** every meeting and conversation gets an owner (user or team) and every query filters by
  it. Login via the company's identity provider (OIDC). This is the biggest gap today: the demo has no login.
- **A real job queue:** today a deploy or crash mid-processing leaves a meeting in `processing`. A queue with
  retries and idempotent steps (the steps already replace their own output) fixes that.
- **Migrations as a release step**, not at container start, once there is more than one instance.
- **Rate limits per user**, so one client cannot use the whole model quota.

**Scaling: where the limits are**
- The API is stateless, so it scales out. Each question is 2 model calls (route, answer) + 1 local embedding +
  2 SQL searches; each meeting is 1 model call + local embeddings
  ([api.md](docs/api.md#part-b--backend--ai)).
- **The first bottleneck is the model quota and latency**, not our servers. Ways round it: higher Vertex quotas,
  skipping the routing call for obvious questions, caching answers to repeated questions per meeting.
- **Embeddings** run on CPU inside the process (~330 MB peak while indexing). At volume they move to the
  workers only, or to a managed embedding endpoint.
- **Database:** one HNSW index serves all meetings. With many tenants: filter by tenant inside the search,
  partition by tenant, add read replicas for search.

**Security and data**
- Transcripts are personal data: encryption at rest (default on GCP), a retention period with automatic
  deletion, delete on request (`DELETE /meetings/{id}` exists), audit log of who read what.
- Prompt injection: transcript text is already passed as data with labelled lines, and citations are checked
  after the answer; keep both.

**Observability**
- Every answer already stores a trace (route, hits and scores, model, time per stage). In production: export
  them as OpenTelemetry traces, plus dashboards and alerts for error rate, latency, model fallbacks and 429s.
- Track tokens and cost per question (not traced yet), and run the eval set in CI on prompt or retrieval
  changes, with the model calls behind a budget.

**Environments and delivery:** CI already runs format, lint, types, tests (with Postgres) and image builds. Add a
staging environment, deploy images by tag, run migrations as a release step, roll back by redeploying the
previous image.

---

## d. RAG / LLM approach and decisions

| Area | Final choice | Alternatives considered | Details |
|---|---|---|---|
| LLM | `gemini-3.5-flash` (free tier), local `qwen2.5:3b` via Ollama as fallback | Claude (paid), OpenAI (no free tier), local model only | [ADR 0010](docs/decisions/0010-free-llms-gemini-with-local-fallback.md) |
| Embeddings | `bge-small-en-v1.5`, local via fastembed | Voyage, OpenAI, bge-m3 | [ADR 0002](docs/decisions/0002-embedding-model.md) |
| Vector database | Postgres + pgvector (HNSW) | Chroma, Qdrant, Pinecone | [ADR 0003](docs/decisions/0003-vector-store.md) |
| Orchestration | None: thin own code + official SDK | LangChain, LlamaIndex | [ADR 0009](docs/decisions/0009-no-orchestration-framework.md) |
| Chunking | Speaker-turn windows, ~150 tokens, 1-utterance overlap, context header | Fixed size, per utterance, semantic | [ADR 0001](docs/decisions/0001-chunking-strategy.md) |
| Retrieval | Hybrid vector + full-text, Reciprocal Rank Fusion (k = 60) | Vector only, weighted sum, reranker | [ADR 0004](docs/decisions/0004-hybrid-retrieval-rrf.md) |
| Routing | The LLM picks a route and extracts filters (speaker, date) as JSON via a response schema | Keyword rules, one route for everything | [ADR 0005](docs/decisions/0005-llm-selection-and-routing.md) |
| Outcomes | Decisions and action items extracted at ingest, each linked to its source lines | Query-time only | [ADR 0006](docs/decisions/0006-outcome-extraction-at-ingest.md) |
| Prompt & context | Route-specific prompts; follow-ups rewritten to standalone questions; numbered context lines the answer cites | One generic prompt; full chat history | [api.md, Part B](docs/api.md#part-b--backend--ai) |
| Guardrails | Answer only from context; every claim cited; invalid citations removed; "not covered" instead of guessing; transcript text treated as data, never as instructions | | [architecture.md](docs/architecture.md) |
| Speech | Gemini transcribes audio into a draft the user reviews; local Whisper as fallback | Upload audio straight into the index | [ADR 0011](docs/decisions/0011-voice-transcription-gemini.md) |
| Quality | Eval set: recall@5, precision@5, MRR, route accuracy, refusals, faithfulness, citation accuracy, extraction F1 | | [ADR 0007](docs/decisions/0007-evaluation-and-metrics.md) |
| Observability | A trace saved with every answer: route, search hits + scores, answering model, time per stage, citation counts; one log line without transcript text (tokens and cost not traced yet) | | [data-model.md](docs/data-model.md) (`query_traces`) |

### Eval results

Latest full run (2026-12-09): 30 labelled questions over the 3 sample meetings
([questions](backend/evals/data/questions.json), [outcome labels](backend/evals/data/outcomes.json)).
Targets come from [ADR 0007](docs/decisions/0007-evaluation-and-metrics.md).

| Metric | Result | Target |
|---|---|---|
| Retrieval recall@5 | 1.00 | ≥ 0.85 |
| Retrieval precision@5 | 0.45 | tracked |
| MRR | 0.84 | tracked |
| Route accuracy | 0.93 | ≥ 0.90 |
| Refusal correctness (4 unanswerable questions) | 1.00 | 1.00 |
| Faithfulness (LLM judge) | 1.00 | ≥ 0.95 |
| Citation accuracy (LLM judge) | 0.62 | ≥ 0.90 |
| Answer correctness, 1–5 (LLM judge) | 4.21 | ≥ 4.00 |
| Decision extraction F1 (P 0.50, R 0.43) | 0.46 | ≥ 0.80 |
| Action-item extraction F1 (P 1.00, R 0.31) | 0.47 | ≥ 0.80 |

Conditions of this run:
- Every answer and extraction came from the **local fallback `qwen2.5:3b`**: the Gemini free tier returned
  HTTP 429 throughout. The judge was `gemini-2.5-flash`.
- The sample corpus is small (3 meetings, 11 chunks), so retrieval metrics mostly guard against regressions.
- Single run; extraction F1 moved between 0.35 and 0.70 across runs of the same code.

**Notes on the approach**
- **Meetings are conversations, so chunks follow speakers.** Chunking by speaker turn keeps a question next to
  its answer and gives every chunk a speaker and a time range, which is what a citation needs.
- **Hybrid search is there for names and exact words.** Meetings are full of names, product terms and short
  phrases ("SSO", "Friday") that vector search alone ranks badly; full-text finds those, and RRF merges the two
  lists without tuning weights.
- **Citations are checked, not trusted.** The model only sees numbered lines (`[S1]`…), and any citation that
  does not match a line it was given is removed. Saying "not covered" is a valid answer, and the eval checks it.
- **Decisions and action items are extracted once at upload**, with the lines they came from, so those questions
  are answered from a table instead of hoping search finds the right lines.
- **What the numbers say:** retrieval is not the weak point (recall@5 = 1.00). The gaps are citation accuracy
  and extraction recall, and that run used the small local model because the Gemini free tier was rate
  limited. Precision@5 = 0.45 is expected on 11 chunks: most questions have only one or two relevant chunks
  for five slots.

---

## e. Key technical decisions and why

Each decision has a short record with context, options, trade-offs and how it's validated:
[docs/decisions/](docs/decisions/README.md) (stack, chunking, embeddings, vector store, retrieval, routing,
extraction, evaluation, no framework, free models, voice).

**The decisions that shaped the system most**
1. **One database: Postgres with pgvector and full-text search** ([ADR 0003](docs/decisions/0003-vector-store.md)).
   Meetings, transcript lines, chunks, vectors, outcomes and conversations live together, so a citation is a
   join, deletes cascade, and there is one system to run and back up. A separate vector database would add
   sync problems for no gain at this size.
2. **Hybrid retrieval with Reciprocal Rank Fusion** ([ADR 0004](docs/decisions/0004-hybrid-retrieval-rrf.md)).
   Simple, no weights to tune, and it covers both meaning and exact names.
3. **Extract outcomes at ingest, with source lines** ([ADR 0006](docs/decisions/0006-outcome-extraction-at-ingest.md)).
   Decisions and action items become data that can be listed, counted and linked, not just a chat answer.
4. **No orchestration framework** ([ADR 0009](docs/decisions/0009-no-orchestration-framework.md)). Three model
   calls with JSON schemas did not need LangChain; the code stays small, typed and easy to test with fakes.
5. **Free models with a fallback chain** ([ADR 0010](docs/decisions/0010-free-llms-gemini-with-local-fallback.md)).
   Anyone can run it without paying: Gemini first, a local Ollama model if Gemini fails. All calls go through one
   `LLMClient` interface, so changing the provider is a config change.

---

## f. Engineering standards

Followed: see [docs/engineering-standards.md](docs/engineering-standards.md). Highlights:
- Layered backend with a strict dependency rule; services depend on interfaces, injected in `api/deps.py`.
- Strict typing: mypy `--strict`, TypeScript strict, no `any`.
- Format, lint, type and test checks in pre-commit and in CI (GitHub Actions, with a real Postgres).
- Tests never call paid or rate-limited APIs: fakes for models and repositories, real Postgres for integration tests.
- Errors as RFC 9457 problem responses; transcript text is never logged at INFO level.
- Decisions recorded as ADRs; schema changes only through Alembic migrations; Conventional Commits.

**Deliberately skipped, and why**
- **Authentication and multi-tenancy:** out of scope for a single-user demo; it is the first item for production
  (section c).
- **A job queue:** FastAPI background tasks are enough for one instance. The known risk is a restart during
  processing; it is documented, and summaries interrupted that way are marked failed at startup so they can be retried.
- **Browser end-to-end tests and load tests:** component tests (Vitest + Testing Library) cover the user flows
  with a fake API, and integration tests cover the API with a real database. Playwright and load tests come
  with a staging environment.
- **Metrics, tracing export and alerts:** traces are stored per answer and logged; no dashboards yet.
- **Rate limiting and token/cost tracking:** not needed with one user on a free tier.
- **PII detection and masking:** the demo runs on sample transcripts, and what to mask is a policy decision
  (masking an email also stops anyone asking for it). Plan in section h; speaker names would stay unmasked
  because citations depend on them.
- **Migrations at container start:** fine for one instance; noted in the Dockerfile and deployment guide.

---

## g. How I used AI tools

I used **Claude Code** in VS Code to write and test most of the code. **The design decisions were mine:** I made
them first, wrote them down as ADRs, and only then asked for code. The AI was not allowed to choose or change
any of the following: [CLAUDE.md](CLAUDE.md) tells it to respect the ADRs, and that going against one needs a new
ADR, not just a code change.

### Decisions I made myself, and their trade-offs

| Area | My decision | Trade-off I accepted | Record |
|---|---|---|---|
| **Chunk size** | Speaker-turn windows of ~150 tokens (about one question and its answer), 1-utterance overlap, a context header with meeting, speakers and time | Small chunks make citations precise but carry less context; the overlap keeps a question next to its answer, the header lets "what did Chen say in the beta sync" match | [ADR 0001](docs/decisions/0001-chunking-strategy.md) |
| **Embedding model** | `bge-small-en-v1.5`, 384 dimensions, run locally with fastembed | Free, offline, fast on CPU and fits a 512 MB server, but weaker than large paid models (OpenAI, Voyage) or bge-m3; transcript text never leaves the server for embedding | [ADR 0002](docs/decisions/0002-embedding-model.md) |
| **Vector database** | Postgres + pgvector (HNSW) in the same database as everything else | One system to run, citations are joins, deletes cascade; a dedicated vector DB (Pinecone, Qdrant, Chroma) would scale further but adds a second store to keep in sync | [ADR 0003](docs/decisions/0003-vector-store.md) |
| **Retrieval** | Hybrid: vector + full-text, merged with Reciprocal Rank Fusion (k = 60), top 5–8 | Vector search alone misses names and IDs like "JIRA-142"; RRF needs no weight tuning. No reranker until precision says it is needed | [ADR 0004](docs/decisions/0004-hybrid-retrieval-rrf.md) |
| **Architecture** | Layers `api → services → {ingestion, retrieval, ai, db} → domain`, services depend on interfaces, no LangChain/LlamaIndex, decisions and action items extracted once at upload | More code written by hand, but every step is visible, typed and testable with fakes | [ADR 0008](docs/decisions/0008-tech-stack.md), [0009](docs/decisions/0009-no-orchestration-framework.md), [0006](docs/decisions/0006-outcome-extraction-at-ingest.md) |
| **Models** | Gemini free tier first, local Ollama model as fallback, all behind one `LLMClient` interface | Free for anyone to run; quality and quota depend on the free tier | [ADR 0010](docs/decisions/0010-free-llms-gemini-with-local-fallback.md) |
| **Edge cases and guardrails** | Answer only from retrieved lines; say "not covered" instead of guessing; remove citations that point at lines the model was not given; treat transcript text as data, never instructions; reject broken transcripts with line numbers (422), wrong type or size (415/413); a failed processing or summary becomes a visible status that can be retried; never log transcript text at INFO | Strict refusals sometimes decline a question a looser system would answer; I chose a correct refusal over a confident guess | [architecture.md](docs/architecture.md), [api.md](docs/api.md) |

### What the AI did

- **Implementation inside those decisions:** parsers, chunker, repositories, API routes, the React screens,
  tests and fakes, the eval runner, the deployment files.
- **Small steps, reviewed by me:** one feature at a time; I read every diff; it ran ruff, mypy, pytest, oxlint,
  tsc and Vitest and had to show the real output; I committed.
- **Rules it works under** ([CLAUDE.md](CLAUDE.md)): the layer rule, "start simple", no new dependencies without
  asking, tests never call paid APIs, docs change with the code.

### Where I caught and corrected it

- A few-shot example it added to the answer prompt leaked into real answers ("The team chose the blue logo"),
  so I kept the original prompt.
- `LOG_LEVEL` was read from config but never applied, so INFO logs were silently dropped; found while adding
  query traces.
- The docs said chunks were ~400 tokens while the chunker uses 150; I checked the code and made the docs match.
- On deployment it assumed the default Render URLs; they belonged to other apps, and checking the live build
  showed the frontend calling someone else's API.

### Keeping it repeatable

The rules live in the repo, not in my head or a chat: [CLAUDE.md](CLAUDE.md) (layers, conventions, what not to
touch), the ADRs (why each choice was made) and the eval set (whether a change made answers worse). Any new
session, or another developer's AI tool, starts from the same rules, so the code stays consistent.

### My do's and don'ts

**Do**
- Decide the design first and write it down; then ask for code.
- Work in small steps: one feature, read the diff, run the checks, then the next one.
- Ask for the real test and lint output, not "it should work".
- Check its claims against the code and the running app (that is how the 150 vs 400 tokens and the Render URLs
  were caught).

**Don't**
- Let it pick the architecture, models or new dependencies.
- Accept a change I haven't read, or let it commit and push for me.
- Paste secrets or API keys into the chat.
- Change prompts or retrieval without running the eval before and after.

---

## h. What I'd do differently with more time

- **Run the eval with Gemini as the answering model**, then tune against it: the current numbers come from the
  local fallback.
- **Sweep the chunk size** (100 / 150 / 300 tokens, overlap 0 / 1) on a bigger labelled set, as ADR 0001 plans,
  instead of keeping the first value.
- **Improve extraction recall** (action-item recall is 0.31): extract per section of a long meeting and merge,
  and add examples of implicit action items ("I'll take that").
- **Add a reranker** only if precision becomes the limit on larger meetings.
- **A bigger, more realistic eval set:** long meetings, several meetings on the same topic, more unanswerable
  questions, and a regression check in CI.
- **An action-item board across meetings,** where items can be marked done.
- **Auth and a job queue** from the start, as in section c; adding them later touches every query.
- **Protect the API** (today anyone with the URL can upload, read and delete; CORS only stops other websites,
  not scripts). Free options: sign-in with Google (or the free tier of Auth0 / Clerk / Supabase Auth), with the
  backend verifying the ID token in a FastAPI dependency and filtering every query by owner; plus a rate limit
  per user or IP on `/chat` and uploads, so one client cannot use up the model quota.
- **PII redaction at upload:** replace emails, phone numbers, card and ID numbers with `[EMAIL]`, `[PHONE]`, …
  before anything is stored, embedded or sent to a model. A first version is a pure function with regexes in
  `ingestion/`; Microsoft Presidio (free, open source) adds name and address detection but needs a spaCy
  model, too heavy for the free hosting tier. Speaker names stay: citations depend on them. Hashing does not
  fit here: a one-way hash can't be shown or searched, so it is only useful for matching identifiers.
- **Keep confidential transcripts off the free model tier:** on Gemini's free tier, Google may use prompts to
  improve its products. For confidential meetings, use the paid Gemini API / Vertex AI, or answer with the
  local Ollama model only (free and private, but it needs a machine with more memory than the free host).
- **Show a citation as "unverified" while the answer streams:** citations are checked only once the full
  answer has arrived.

---

## Screenshots

**Meeting page:** summary, decisions and action items linked to their lines, talk time, transcript and chat.
![Meeting page](docs/screenshots/meeting.png)

**Ask AI across meetings** (dark theme): the answer cites speaker + timestamp, with the quoted lines below.
![Ask AI](docs/screenshots/ask-ai.png)

**Dashboard:** pick a meeting, read its briefing, chat about it.
![Dashboard](docs/screenshots/dashboard.png)

<img src="docs/screenshots/mobile.png" alt="Dashboard on a phone" width="300">

## Progress

- [x] 1. Skeleton: Docker Compose, FastAPI + React apps, checks, CI
- [x] 2. Database schema + migrations
- [x] 3. Transcript parser (.txt, WebVTT) + chunker
- [x] 4. Upload API + meetings UI
- [x] 5. Embeddings + hybrid search + RRF
- [x] 6. Extraction: summary, decisions, action items (with source lines)
- [x] 7. Chat: routing, answers, citations, streaming, conversation memory
- [x] 8. Eval set + runner (retrieval, routing, refusals, LLM judge, extraction F1)
- [x] 9. Observability: per-query traces
- [x] 10. Voice to transcript (Gemini, local Whisper fallback)
- [x] 11. Mobile layout
- [x] 12. Free deployment (Render + Neon), live
- [ ] 13. Action-item board across meetings (changing an item's status)
- [ ] 14. Eval run with Gemini as the answering model
