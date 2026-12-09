# Architecture Decision Records

One file per significant decision: context → options considered → decision → consequences → how we validate it.
Status is `Accepted` once chosen, `Proposed` while it still needs evaluation data to confirm.
Never rewrite an accepted ADR to change the decision: add a new ADR that supersedes it.

| # | Decision | Status |
|---|---|---|
| [0001](0001-chunking-strategy.md) | Speaker-turn windows (~150 tokens, 1-turn overlap) with a context header | Proposed: confirm with chunk-size sweep |
| [0002](0002-embedding-model.md) | Local `bge-small-en-v1.5` via fastembed, behind an `Embedder` interface | Proposed: confirm recall@5 meets target |
| [0003](0003-vector-store.md) | PostgreSQL + pgvector (HNSW) | Accepted |
| [0004](0004-hybrid-retrieval-rrf.md) | Hybrid retrieval: vector + full-text, merged with Reciprocal Rank Fusion | Accepted |
| [0005](0005-llm-selection-and-routing.md) | Claude Opus 5.5 for answers, Claude Haiku 5.5 for query routing | Superseded by 0010 (model choice) |
| [0006](0006-outcome-extraction-at-ingest.md) | Extract decisions and action items at ingest time, not only at query time | Accepted |
| [0007](0007-evaluation-and-metrics.md) | Evaluation: recall@k / precision@k / MRR, faithfulness, citation accuracy, F1 for extraction | Accepted |
| [0008](0008-tech-stack.md) | Tech stack: FastAPI + SQLAlchemy, React + Vite + TS, Docker Compose, generated API types | Accepted |
| [0009](0009-no-orchestration-framework.md) | No LangChain/LlamaIndex: thin own code + official `anthropic` SDK | Accepted (SDK part superseded by 0010) |
| [0010](0010-free-llms-gemini-with-local-fallback.md) | Free models: Gemini Flash first, local `qwen2.5:3b` via Ollama as fallback | Proposed: confirm with per-model eval |
| [0011](0011-voice-transcription-gemini.md) | Voice to transcript: Gemini (speakers + timestamps), local Whisper fallback; reviewed by the user before upload | Proposed: confirm on real recordings |

## Template

```
# NNNN. Title
Status: Proposed | Accepted | Superseded by NNNN    Date: YYYY-MM-DD
## Context        what problem, what constraints
## Options        what was considered, pros/cons
## Decision       what we chose
## Consequences   trade-offs we accept, what it makes harder
## Validation     metric + threshold that would make us revisit
```
