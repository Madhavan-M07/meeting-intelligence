# 0009. No LLM orchestration framework

Status: Accepted; the SDK choice is superseded by 0010 (`google-genai` + Ollama HTTP)    Date: 2026-12-08

## Context

The pipeline has five steps: route → retrieve → build prompt → generate → validate citations.
We need full control over prompt text, the citation format, token and cost logging, and retries.

## Options

| Option | Pros | Cons |
|---|---|---|
| LangChain | Many integrations, quick demos | Layers of abstraction hide the actual prompt and request; frequent breaking changes; harder to debug and test |
| LlamaIndex | Strong RAG building blocks | Opinionated indexing that conflicts with our speaker/timestamp chunking and Postgres schema |
| **Own thin code + official `anthropic` SDK** | Every prompt and request is visible in our code; easy to unit test with fakes; no extra dependency churn | We write ~200 lines of glue ourselves |

## Decision

No framework. Small, single-purpose modules in `app/ai/` and `app/retrieval/` behind interfaces
(`LLMClient`, `Embedder`, `Retriever`), and the official `anthropic` SDK for all Claude calls.

## Consequences

- Features such as agents or many tool integrations would need building ourselves. Revisit if the product needs them.
- New team members only need to know Python and the SDK, not a framework.
