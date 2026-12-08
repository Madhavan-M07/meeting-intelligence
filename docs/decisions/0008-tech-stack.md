# 0008. Tech stack

Status: Accepted    Date: 2026-12-08

## Context

We need: a RAG pipeline with an offline eval harness, a typed HTTP API with streaming answers,
a rich interactive UI (citations that jump to the transcript, action-item board), and one-command local setup.
The team should be able to read and change any part quickly.

## Decision and reasoning

| Layer | Choice | Why | Alternatives rejected |
|---|---|---|---|
| Backend language | **Python 3.12** | Strongest ecosystem for embeddings, retrieval and evaluation (fastembed, numpy, pytest); same language for the pipeline and the eval scripts | Node/TS: weaker ML/eval libraries |
| API framework | **FastAPI** | Async (LLM and DB calls are I/O-bound); Pydantic validation at the boundary; **OpenAPI docs generated from code**, so API docs never drift; native streaming for SSE | Django: heavy, ORM and admin we don't need; Flask: no built-in validation, async or OpenAPI |
| Validation / settings | **Pydantic v2, pydantic-settings** | One typed model per request/response; config is validated at startup and fails fast | Hand-written validation |
| DB access | **SQLAlchemy 2 (async) + Alembic** | Mature, typed, works with pgvector; Alembic gives versioned, reviewable migrations | Raw SQL everywhere: no migrations story; SQLModel: thinner ecosystem |
| Database | **Postgres 16 + pgvector** | See ADR 0003 | |
| Frontend | **React 19 + Vite 8 + TypeScript 7** (current defaults of the official Vite template) | Interactive SPA; Vite has fast builds and HMR; TS catches contract errors at compile time | Next.js: SSR/SEO not needed, and mixing server code into the frontend blurs the frontend/backend boundary; plain JS: no type safety |
| Server state | **TanStack Query** | Caching, retries and polling (meeting processing status) without hand-written state code | Redux: too much ceremony for server data |
| API types in frontend | **openapi-typescript**, generated from the backend's OpenAPI | The backend is the single source of truth; a breaking API change fails the frontend build. **Note (2026-12-08):** openapi-typescript 7 still declares a TypeScript 5 peer dependency; resolve when adding it in milestone 4 (newer release, or run it via npx outside the project deps) | Hand-written TS types that drift |
| Packaging | **uv** (backend), **npm** (frontend) | uv: fast, lockfile, reproducible | pip + requirements.txt: no lock by default |
| Quality tools | ruff, mypy, pytest · oxlint, Prettier, Vitest | Standard, fast, enforced in pre-commit and CI. oxlint is the Vite template default and much faster than ESLint | ESLint: slower, more config |
| Runtime | **Docker Compose** (`db`, `backend`, `frontend`) | One command to run; the same images go to a cloud container service | Kubernetes: unnecessary at this stage |

## Consequences

- Two languages (Python + TS). The generated OpenAPI types keep the contract between them safe.
- A SPA needs CORS configured for local dev. In production, serve it behind the same origin (a reverse proxy).
