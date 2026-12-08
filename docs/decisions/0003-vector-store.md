# 0003. Vector store: PostgreSQL + pgvector

Status: Accepted    Date: 2026-12-08

## Context

We store relational data (meetings, utterances, action items, decisions) and chunk vectors, and we need
keyword search, metadata filters (speaker, meeting, date) and simple operations (deleting a meeting removes everything about it).

## Options

| Option | Pros | Cons |
|---|---|---|
| **Postgres + pgvector** | One database for relational data, vectors and full-text search (`tsvector`); hybrid search and filters in one SQL query; transactions keep chunks and meetings consistent; managed on AWS RDS / GCP Cloud SQL / Azure | Not built for billions of vectors; Postgres full-text ranking (`ts_rank`) is not true BM25 |
| ChromaDB | Very quick to start, embedded | Weak keyword/hybrid search; a second store to keep in sync with relational data |
| Qdrant / Weaviate | Strong filtering, built for vectors, hybrid support | Extra service to run; still need Postgres for relational data |
| Pinecone (managed) | No ops, scales far | Vendor lock-in, cost, data leaves the system, no local dev parity |

## Decision

**Postgres 16 + pgvector**, with an **HNSW** index on cosine distance and a GIN index on a `tsvector` column.

## Consequences

- One service in Docker Compose instead of two. Backup, migrations and access control work the same for everything.
- Scaling limit is high enough for this product: HNSW in pgvector handles millions of chunks.
  At far larger scale, move vectors to a dedicated store behind the same retrieval interface.

## Validation

Revisit if p95 retrieval latency goes above **200 ms** at expected data volume, or if the corpus grows past ~10M chunks.
