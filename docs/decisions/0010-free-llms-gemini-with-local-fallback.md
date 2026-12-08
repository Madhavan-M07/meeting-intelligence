# 0010. Free language models: Gemini first, local Ollama model as fallback

Status: Proposed    Date: 2026-12-08
Supersedes the model choice in [0005](0005-llm-selection-and-routing.md) and the SDK choice in
[0009](0009-no-orchestration-framework.md). The routes, and the reasons for RAG over full context in 0005,
still apply.

> DRAFT written by the AI assistant from the decisions made in chat. The owner should review
> and rewrite the reasoning in their own words.

## Context

- The project must run at **zero cost**: no paid API key.
- The development machine has 7.4 GB RAM and no dedicated GPU, so only small local models (about 3B
  parameters) run, at about 10-30 s per answer on CPU.
- Anyone cloning the repo should be able to run it, ideally even without any API key.

## Options

| Option | Pros | Cons |
|---|---|---|
| Claude Opus/Haiku (0005) | Strong grounding and citations | Paid API, separate from a Claude subscription |
| OpenAI | Good models | No real free tier |
| **Gemini Flash, free tier** | Free, fast (~2 s), good quality, JSON-schema output | Measured 2026-12-08: `gemini-3.5-flash` allows **5 requests/minute and 20/day**; Flash-Lite and newer models often answered 503 (busy). Each question uses 2 calls, so about 10 questions a day. On the free tier, Google may use prompts to improve its products |
| **Local model via Ollama (`qwen2.5:3b`)** | Free, offline, private, needs no key | Slow on CPU; weaker reasoning and citation discipline; needs Ollama installed |
| Local model only | Fully private | Too slow and weak as the only model on this hardware |

## Decision

- **Main model:** `gemini-3.5-flash` through the official `google-genai` SDK.
- **Fallback:** `qwen2.5:3b` served by Ollama on the host, called over its HTTP API.
- One `FallbackLLMClient` tries them in order. It falls back on any failure (quota, 503, network,
  invalid JSON), but **never in the middle of a streamed answer**, so two models' text is never mixed.
- Without `GEMINI_API_KEY`, only the local model is used.
- Routing uses the **same** model with a JSON schema, not a separate small model. If the JSON is invalid,
  the router falls back to plain search with no filters.
- Model names, URLs and timeouts come from config (`GEMINI_MODEL`, `OLLAMA_MODEL`, `OLLAMA_BASE_URL`).

## Consequences

- Cost per question and per uploaded meeting is **$0**.
- Answer quality depends on which model answered. Traces must record the model, so the eval can be
  run per model.
- Free-tier privacy: fine for sample transcripts, **not for confidential meetings**. The README must say so.
- Ollama's default context window is small and it silently drops longer prompts, so the client sets
  `num_ctx` to 8192 explicitly.
- Two providers means two small clients to maintain, behind one `LLMClient` interface.
- Because of the free-tier limits, a model that is unavailable (quota, 503, network) is skipped for 60 s
  (`COOLDOWN_S`), so requests go straight to the local model instead of waiting for a call that will fail.
- The local 3B model often ignored the citation rule (0 of 3 test answers cited). Repeating the rule after the
  question (`answer_reminder_v1.md`) fixed it (3 of 3), but its answers can still ramble; replies are capped at
  512 tokens. Gemini is clearly better when its quota allows.

## Validation

- Run the eval (ADR 0007) with Gemini and with the local model separately: faithfulness, citation accuracy,
  router accuracy (target ≥ 90%).
- If the local model's citation accuracy is too low, show a "lower-quality local model" notice in
  the UI when it answers, or remove it as a fallback.
