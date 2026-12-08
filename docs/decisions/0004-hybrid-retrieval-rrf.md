# 0004. Hybrid retrieval with Reciprocal Rank Fusion

Status: Accepted    Date: 2026-12-08

## Context

Meeting questions mix two kinds of matching:
- **Exact tokens**: names ("Priya"), ticket IDs ("JIRA-142"), product codes, acronyms. Vector search is weak at these.
- **Paraphrase**: "when are we launching?" vs "ship the beta Friday". Keyword search misses these.

## Options

| Option | Pros | Cons |
|---|---|---|
| Vector only | Simple, handles paraphrase | Misses names, IDs and rare terms |
| Keyword only | Exact matches | Misses paraphrase |
| Hybrid, weighted score sum | Uses both | Cosine similarity and `ts_rank` are on different scales; the weights need constant re-tuning |
| **Hybrid, Reciprocal Rank Fusion** | Uses rank, not raw score, so no normalisation needed; robust; one constant | Ignores how big the score gap is |
| Add a cross-encoder reranker | Best precision | Extra model and latency; a later step if precision is low |

## Decision

Run vector search and full-text search (top 20 each) with the same metadata filters, then merge with **RRF**:

```
score(chunk) = Σ over result lists  1 / (k + rank_in_list),   k = 60
```

`k = 60` is the standard value from the original RRF paper (Cormack et al., 2009). It reduces how much
the top few ranks dominate. Take the top **5–8** merged chunks for the prompt, after removing overlap duplicates.

## Consequences

- Two queries per question instead of one. Both run in the same database and take only a few milliseconds.
- No score threshold comes for free. Use "no chunk appears in either list's top results" as one signal for "not discussed".

## Validation

Compare vector-only, keyword-only and hybrid-RRF on the eval set: **recall@5** and **MRR**.
Hybrid should be at least as good as the better single method. If not, revisit.
