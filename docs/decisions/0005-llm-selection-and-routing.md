# 0005. LLM selection and query routing

Status: Superseded by 0010 (model choice)    Date: 2026-12-08

## Context

Two LLM jobs with different needs:
1. **Answer generation**: must follow strict grounding and citation rules, reason across several
   chunks, and return structured output (answer + citations).
2. **Query routing**: classify the question type and pull out filters (speaker, meeting). It runs on every
   query, so it must be cheap and fast.

## Options

| Job | Options considered | Choice |
|---|---|---|
| Answering | Claude Opus 5.5, Claude Sonnet 5.5, GPT-class models, local open models | **`claude-opus-5-5`**: strongest at following instructions and grounded citation; 1M context; structured outputs; $4 / $20 per M tokens |
| Routing | Same model as answering, rule-based regex, small LLM | **`claude-haiku-5-5`**: $0.10 / $0.50 per M tokens, low latency, good enough for a 5-way classification |

Routes: `factual_qa`, `summary`, `decisions`, `action_items`, `speaker_specific`. Each route has its own prompt template.

## Why RAG at all, when a whole meeting fits in a 1M context?

- The corpus is **many meetings**. Sending all of them on every question costs too much and is too slow.
- Smaller, focused context gives more **precise citations** and fewer distractions.
- Exception: **summary** questions about one meeting send the full transcript, because top-k retrieval
  loses coverage, and coverage is the whole point of a summary.

## Decision

Opus 5.5 for answers (effort `medium`, streaming to the UI), Haiku 5.5 for routing (structured output).
Model IDs come from config. All calls use the official `anthropic` SDK, and refusal fallbacks are enabled for Opus.

## Consequences

- Two models means two prompt sets to maintain.
- If the router misclassifies a question, it falls back to the `factual_qa` route, which is the safe default.

## Validation

- Router accuracy on the labelled eval questions **≥ 90%**.
- Try `claude-sonnet-5-5` on the answer eval. If faithfulness and correctness hold, consider it to cut cost.
- Log tokens and cost per query (see CLAUDE.md, Observe step).
