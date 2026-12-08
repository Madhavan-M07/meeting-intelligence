# Architecture

How the system is split, what each part owns, and the rules for how the parts talk to each other.
The reasoning behind each choice is in [`decisions/`](decisions/README.md).

## System overview

```mermaid
flowchart LR
    UI["Frontend (React SPA)"] -- "REST + SSE /api/v1" --> API

    subgraph Backend [Backend: FastAPI]
        API["api/ (HTTP layer)"] --> SVC["services/ (use cases)"]
        SVC --> ING["ingestion/ (parse, chunk)"]
        SVC --> RET["retrieval/ (hybrid search, RRF)"]
        SVC --> AI["ai/ (LLM, embeddings, prompts, guardrails)"]
        SVC --> REPO["db/ (repositories)"]
        ING & RET & AI --> DOM["domain/ (pure models)"]
    end

    REPO --> PG[("Postgres + pgvector")]
    RET --> PG
    AI -- "google-genai SDK" --> GEMINI["Gemini API (free tier)"]
    AI -. "fallback, HTTP" .-> OLLAMA["Ollama (local model)"]
    AI --> EMB["fastembed (local model)"]
```

Three top-level parts, each with one job:

| Part | Owns | Does not do |
|---|---|---|
| **Frontend** (`frontend/`) | UI, user interaction, rendering answers and citations | Business logic, prompts, direct DB or LLM access |
| **Backend** (`backend/app/` minus `ai/`) | HTTP API, use cases, persistence, retrieval, ingestion | Prompt text or SDK calls outside `ai/` |
| **AI layer** (`backend/app/ai/`) | Everything model-related: LLM client, embeddings, prompts, routing, guardrails | HTTP, database access |

The AI layer is a **package inside the backend, not a separate service**. A separate service would add a network
hop, deployment and ops cost with no benefit at this scale. Because its boundary is already clean
(interfaces only), it can be moved into its own service later if it needs to scale on its own.

## Backend layers and the dependency rule

```
api  →  services  →  { ingestion, retrieval, ai, db }  →  domain
```

**Dependencies point inward only.** `domain` imports nothing from the app. `ingestion`, `retrieval` and `ai`
do not import `api` or `services`. `api` never talks to `db` or `ai` directly; it always goes through a service.

| Layer | Responsibility | Rules |
|---|---|---|
| `api/` | Routes, request/response schemas, mapping errors to HTTP, dependency wiring | Thin: validate → call one service method → return. No business logic. |
| `services/` | Use cases: `IngestionService`, `QAService`, `ExtractionService`, `MeetingService` | Orchestrates the steps; holds no SQL and no prompt text. Depends on interfaces, not concrete classes. |
| `domain/` | `Meeting`, `Utterance`, `Chunk`, `Citation`, `Decision`, `ActionItem` and their rules | Pure Python dataclasses/Pydantic models. No I/O. Easiest code to unit test. |
| `ingestion/` | Transcript parsers (`.txt`, `.vtt`), chunker | Pure functions: text in, domain objects out. |
| `retrieval/` | Vector search, full-text search, RRF merge, filters | RRF and deduplication are pure functions; the queries go through repositories. |
| `ai/` | `LLMClient` + Gemini and Ollama implementations behind a fallback client, `Embedder` + fastembed implementation, query router, prompt templates, guardrails | The only place that imports `google.genai` or `fastembed` or calls Ollama. Prompts are versioned files in `ai/prompts/`. |
| `db/` | SQLAlchemy models, session, repositories, Alembic migrations | The only place with SQL/ORM code. Repositories return domain objects, not ORM rows. |
| `observability/` | Structured logging, per-query trace (route, chunks, tokens, latency, cost) | Called by services; never changes behaviour. |

Interfaces (`typing.Protocol`) for `LLMClient`, `Embedder`, `Retriever` and the repositories are injected
through FastAPI dependencies in `api/deps.py`. Tests swap in fakes. No module-level singletons or global clients.

## Frontend structure

```
frontend/src/
├── app/          # app shell, routing, providers (QueryClient, theme)
├── api/          # generated OpenAPI types + one typed client; the only place that calls fetch
├── features/     # one folder per feature, each with its components, hooks and tests
│   ├── meetings/       # upload, list, processing status
│   ├── transcript/     # transcript viewer, jump-to-timestamp
│   ├── chat/           # ask questions, streamed answers, citation chips
│   └── outcomes/       # decisions log, action-item board
├── components/   # shared presentational UI (Button, Card, ...): no data fetching
└── lib/          # small pure helpers (time formatting, etc.)
```

Rules: features don't import from each other (shared code goes to `components/` or `lib/`); components
never call `fetch` directly (only through `api/` and TanStack Query hooks); no `any`.

## Key flows

**Upload:** `POST /meetings` → parse and validate (sync, so format errors come back immediately) → store
utterances → return `202` with status `processing` → background job: chunk → embed → extract outcomes → status `ready`.

**Ask:** `POST /chat` → route (LLM) → retrieve (hybrid + RRF) or read outcome tables → build prompt →
stream the answer (LLM) over SSE → validate citations → send the `citations` event → log the trace.

## Cross-cutting

- **Config:** env vars only, through `app/config.py`. Validated at startup.
- **Errors:** domain errors (e.g. `TranscriptFormatError`) are raised in the inner layers and mapped to HTTP in `api/errors.py`.
- **Security:** transcript text is data, never instructions (prompt-injection defence); upload size and type limits; no transcript content in INFO logs.
