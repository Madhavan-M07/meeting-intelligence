# 0002. Embedding model

Status: Proposed (confirm recall@5 meets target)    Date: 2026-12-08

## Context

The language models (ADR 0010) generate answers; retrieval needs a separate embedding model. Requirements:
- Good retrieval on short conversational English text
- Meeting content is sensitive, so keeping data local is a plus
- Runs inside Docker with no extra API key, so setup is one command
- Low cost and latency at ingest and at query time

## Options

| Option | Pros | Cons |
|---|---|---|
| Hosted: Voyage AI (Anthropic's recommended embedding partner) | Strong retrieval quality, no local compute | Second API key, per-token cost, data leaves the system |
| Hosted: OpenAI `text-embedding-3-small` | Cheap, good quality | Second vendor and key, data leaves the system |
| **Local: `BAAI/bge-small-en-v1.5` via fastembed (ONNX)** | Free, private, 384 dims (small index), CPU-fast, ~130 MB model, no PyTorch in the image | Lower ceiling than the best hosted models |
| Local: `bge-m3` / larger models | Better quality, multilingual | Much heavier image and slower on CPU |

## Decision

Start with **`bge-small-en-v1.5` through fastembed**, behind an `Embedder` interface
(`embed_documents`, `embed_query`). The model name and dimension come from config.

## Consequences

- Switching models means re-embedding everything, and the vector column dimension changes. We need a re-index command.
- English only for now.

## Validation

If **recall@5 < 0.80** on the eval set after chunking is tuned, run the same eval with a hosted model
(Voyage) and switch if the gain is clear. Record both numbers here.
