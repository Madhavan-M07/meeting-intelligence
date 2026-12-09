# 0007. Evaluation and metrics

Status: Accepted    Date: 2026-12-08

## Context

Every other decision (chunk size, embedding model, RRF, prompts) is a trade-off. Without measurement they are opinions.
We evaluate each pipeline stage separately, so that when quality drops we know which stage caused it.

## Eval set (`evals/`)

30 hand-written questions over `data/sample-transcripts/` (`evals/data/questions.json`). Each one records:
`question`, `scope` (meetings asked about), `route`, `speaker`, `answerable`, `evidence` (where the answer
lives, as meeting + printed timestamp, resolved to utterance seqs by the real parser), `reference_answer`.
It includes **unanswerable** questions (the topic was never discussed) and speaker-specific ones.
Plus hand-labelled decisions and action items per meeting (for 0006).

## Metrics

| Stage | Metric | What it tells us | Target (revisit after baseline) |
|---|---|---|---|
| Retrieval | **Recall@k** (k=5): fraction of questions where a gold utterance is in the top-k chunks | Can the model possibly answer? If the evidence is not retrieved, nothing downstream can fix it. **Primary retrieval metric.** | ≥ 0.85 |
| Retrieval | **Precision@k**: fraction of top-k chunks that contain gold utterances | How much noise goes into the prompt | track |
| Retrieval | **MRR** (mean reciprocal rank of first relevant chunk) | Is the evidence near the top? | track |
| Generation | **Faithfulness**: every claim is supported by a cited chunk (LLM judge + spot checks) | Hallucination rate | ≥ 0.95 |
| Generation | **Citation accuracy**: cited utterances actually contain the claim | Are the citations trustworthy? | ≥ 0.90 |
| Generation | **Answer correctness** vs reference answer (LLM judge, 1–5 scale) | End-to-end usefulness | avg ≥ 4 |
| Generation | **Refusal correctness** on unanswerable questions | Says "not discussed" instead of making something up | 100% |
| Routing | Accuracy of predicted route | Right prompt for the question | ≥ 0.90 |
| Extraction | **Precision, Recall, F1** of extracted decisions/action items vs labels | Completeness and correctness of outcomes | F1 ≥ 0.80 |

**Why F1 for extraction:** missing an item lowers recall, and inventing one lowers precision. Both hurt.
F1 (the harmonic mean, `2PR / (P + R)`) penalises being bad at either one, which a plain average would hide.
Retrieval uses recall@k rather than F1, because there the generator can ignore extra chunks but
cannot recover from missing ones.

## Rules

- The eval runs offline from one command and prints a table. Results are committed with any change to
  chunking, embedding, retrieval or prompts, so ADRs 0001/0002/0004 point to real numbers.
- LLM-judge prompts are versioned. Spot-check ~10% of judge verdicts by hand.
- Unit tests never call paid APIs. The eval is the only place that does, and it reports which model answered each call.
