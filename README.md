# Meeting Intelligence

Upload meeting transcripts and ask questions about discussions, decisions and action items.
Every answer is grounded in the transcript and cites **who said it and when**. Click a citation to jump to that line.

> **Status:** early development. See [Progress](#progress).

---

## a. Quick setup

**Prerequisites:** Docker Desktop. For local development without Docker, also [uv](https://docs.astral.sh/uv/) and Node 22+.

```bash
git clone <repo-url> && cd meeting-intelligence
cp .env.example .env          # optional: add a free GEMINI_API_KEY; without it the local Ollama model is used
docker compose up --build
```

| Service | URL |
|---|---|
| App (frontend) | http://localhost:5173 |
| API | http://localhost:8000 |
| API docs (OpenAPI, interactive) | http://localhost:8000/docs |

### Local development (without Docker for the apps)

```bash
# Database (Postgres in Docker)
docker compose up -d db

# Backend
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:create_app --factory --reload

# Frontend (separate terminal)
cd frontend
npm ci
npm run dev
```

### Checks (the same ones CI runs)

```bash
cd backend  && uv run ruff format --check . && uv run ruff check . && uv run mypy app tests && uv run pytest
cd frontend && npm run format:check && npm run lint && npm run typecheck && npm test && npm run build
```

Integration tests use a separate `meetings_test` database on the `db` container, created and migrated
automatically. They are skipped when Postgres is not running (`docker compose up -d db`).

Optional pre-commit hooks: `backend/.venv/Scripts/pre-commit install` (Windows) or `backend/.venv/bin/pre-commit install`.

---

## b. Architecture overview

```mermaid
flowchart LR
    UI["Frontend<br/>React + Vite"] -- "REST + SSE" --> API["Backend<br/>FastAPI"]
    API --> SVC["Services"]
    SVC --> RET["Retrieval<br/>vector + full-text + RRF"]
    SVC --> AI["AI layer<br/>LLMs · embeddings · guardrails"]
    RET --> PG[("Postgres + pgvector")]
    SVC --> PG
    AI --> GEMINI["Gemini API (free tier)"]
    AI -. fallback .-> OLLAMA["Ollama (local model)"]
```

| Document | What's in it |
|---|---|
| [docs/product-spec.md](docs/product-spec.md) | Input formats, outputs, screens |
| [docs/architecture.md](docs/architecture.md) | Frontend / backend / AI split, layers, dependency rule, flows |
| [docs/api.md](docs/api.md) | Every endpoint with request/response shapes; the AI calls |
| [docs/data-model.md](docs/data-model.md) | Database schema |
| [docs/decisions/](docs/decisions/README.md) | Architecture Decision Records (the "why") |

---

## c. Productionizing and scaling on a hyperscaler

_To be written by the author._

<!-- Topics to cover in your own words:
     - Hosting: which managed services (containers, Postgres + pgvector, secrets, object storage for uploads)
     - Background work: moving ingestion/extraction to a queue + workers
     - Scaling: what scales horizontally, where the bottlenecks are (LLM rate limits, embeddings, DB)
     - Security: auth, multi-tenancy, PII in transcripts, data retention
     - Reliability: retries, timeouts, fallbacks, migrations, backups
     - Observability in production: tracing, dashboards, alerts, cost monitoring
     - CI/CD and environments
     - Cost estimate per meeting / per question -->

---

## d. RAG / LLM approach and decisions

| Area | Final choice | Alternatives considered | Details |
|---|---|---|---|
| LLM | `gemini-3.5-flash` (free tier), local `qwen2.5:3b` via Ollama as fallback | Claude (paid), OpenAI (no free tier), local model only | [ADR 0010](docs/decisions/0010-free-llms-gemini-with-local-fallback.md) |
| Embeddings | `bge-small-en-v1.5`, local via fastembed | Voyage, OpenAI, bge-m3 | [ADR 0002](docs/decisions/0002-embedding-model.md) |
| Vector database | Postgres + pgvector (HNSW) | Chroma, Qdrant, Pinecone | [ADR 0003](docs/decisions/0003-vector-store.md) |
| Orchestration | None: thin own code + official SDK | LangChain, LlamaIndex | [ADR 0009](docs/decisions/0009-no-orchestration-framework.md) |
| Chunking | Speaker-turn windows, ~400 tokens, 1-utterance overlap, context header | Fixed size, per utterance, semantic | [ADR 0001](docs/decisions/0001-chunking-strategy.md) |
| Retrieval | Hybrid vector + full-text, Reciprocal Rank Fusion | Vector only, weighted sum, reranker | [ADR 0004](docs/decisions/0004-hybrid-retrieval-rrf.md) |
| Outcomes | Decisions and action items extracted at ingest | Query-time only | [ADR 0006](docs/decisions/0006-outcome-extraction-at-ingest.md) |
| Prompt & context | Route-specific prompts; follow-ups rewritten to standalone questions; labelled context lines | One generic prompt; full chat history | [api.md, Part B](docs/api.md#part-b--backend--ai) |
| Guardrails | Answer only from context; every claim cited; invalid citations removed; "not discussed" instead of guessing; transcript treated as data | | [architecture.md](docs/architecture.md) |
| Quality | Eval set: recall@5, precision@5, MRR, faithfulness, citation accuracy, extraction F1 | | [ADR 0007](docs/decisions/0007-evaluation-and-metrics.md) |
| Observability | Per-query trace: route, retrieved chunks + scores, tokens, cost, latency per stage | | [data-model.md](docs/data-model.md) (`query_traces`) |

**Eval results:** _to be added after the eval milestone._

_Author's notes on the approach: to be written._

---

## e. Key technical decisions and why

Each decision has a short record with context, options, trade-offs and how it's validated:
[docs/decisions/](docs/decisions/README.md) (stack, chunking, embeddings, vector store, retrieval, models, extraction, evaluation, no framework).

_Author's summary of the most important decisions: to be written._

---

## f. Engineering standards

Followed: see [docs/engineering-standards.md](docs/engineering-standards.md). Highlights: layered architecture with a
strict dependency rule, dependency injection via interfaces, strict typing (mypy strict, TS strict, no `any`),
formatting/lint/type/test checks in pre-commit and CI, tests that never call paid APIs, ADRs for decisions.

_Standards deliberately skipped, and why: to be written._

---

## g. How I used AI tools

_To be written by the author._ Working log: [docs/ai-usage-log.md](docs/ai-usage-log.md).
The repo's [CLAUDE.md](CLAUDE.md) is the instruction file the AI assistant follows in this codebase.

---

## h. What I'd do differently with more time

_To be written by the author._

---

## Screenshots

_Added as features land: [docs/screenshots/](docs/screenshots/)._

## Progress

- [x] 1. Skeleton: Docker Compose, FastAPI + React apps, checks, CI
- [ ] 2. Database schema + migrations
- [ ] 3. Transcript parser + chunker
- [ ] 4. Upload API + meetings UI
- [ ] 5. Embeddings + hybrid search + RRF
- [ ] 6. Extraction: summary, decisions, action items
- [ ] 7. Chat: routing, answers, citations, streaming
- [ ] 8. Eval set + runner
- [ ] 9. Action-item board, observability, polish
