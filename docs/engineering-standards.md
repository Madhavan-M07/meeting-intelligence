# Engineering standards

These apply to all code, whoever (or whatever) writes it.

## Clean code principles, applied

| Principle | What it means here |
|---|---|
| **Single responsibility** | One reason to change per module/class. A parser parses; it doesn't store or embed. A router handles HTTP; it doesn't build prompts. |
| **Separation of concerns** | Frontend / backend / AI layer, and backend layers, as in [architecture.md](architecture.md). Respect the dependency rule. |
| **Dependency inversion** | Services depend on `Protocol` interfaces (`LLMClient`, `Embedder`, `Retriever`, repositories), and concrete implementations are injected. That's what makes tests fast and models swappable. |
| **Pure core, I/O at the edges** | Parsing, chunking, RRF, deduplication and citation validation are pure functions. I/O lives in `db/`, `ai/` adapters and `api/`. |
| **Explicit over implicit** | No global clients or hidden singletons; config comes in through settings; no magic numbers (named constants with a comment or ADR link). |
| **Meaningful names** | `chunk_utterances(utterances, max_tokens)`, not `process(data)`. Names describe intent; avoid abbreviations. |
| **Small functions** | A function does one thing and reads top to bottom. If it needs a comment for each section, split it. |
| **Fail fast, fail clearly** | Validate at the boundary (Pydantic). Raise specific domain errors; never swallow exceptions; never `except Exception: pass`. |
| **YAGNI / KISS** | Build what's needed now. No speculative abstractions, no plugin systems "for later". |
| **DRY, within reason** | Remove real duplication of knowledge; don't merge code that only looks alike. |

## Code style and tooling

| | Backend | Frontend |
|---|---|---|
| Format | `ruff format` | Prettier |
| Lint | `ruff check` | oxlint (`no-explicit-any` is an error) |
| Types | `mypy --strict` on `app/` | `tsc --noEmit`, `strict: true`, no `any` |
| Tests | pytest | Vitest + Testing Library |

All of these run in **pre-commit hooks** and in **CI**. CI must be green to merge.

## Testing

- **Unit** (most tests): pure functions and services with fake `LLMClient`/`Embedder`/repositories.
- **Integration**: API + real Postgres (Docker) with fake LLM and embedder.
- **Eval** (separate, costs money): real models against `evals/` (see ADR 0007).
- Tests never call paid APIs. Each bug fix comes with a test that would have caught it.

## Git and reviews

- Short-lived branches, small PRs that do one thing.
- Commit messages: [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `refactor:`, `docs:`, `test:`, `chore:`).
- PR description: what changed, why, how it was tested, and eval numbers if retrieval/prompts changed.
- Architecture change → new or updated ADR in the same PR.

## Documentation

- `README.md`: what it is, quick start, links.
- `docs/architecture.md`: structure and rules. `docs/api.md`: API contract. `docs/decisions/`: why.
- Docstrings for public functions where the intent isn't obvious from the name and types. No comments that repeat the code.
- Docs change in the same PR as the code they describe.

## Security and config

- Secrets only in `.env` (git-ignored); `.env.example` lists every variable with a safe placeholder.
- Validate uploads (type, size). Treat transcript content as untrusted data in prompts.
- Pin dependency versions via lockfiles (`uv.lock`, `package-lock.json`).
