# Data model

PostgreSQL 16 + pgvector. Managed with Alembic migrations; the DDL below shows the intended shape.
Deleting a meeting deletes everything derived from it (`ON DELETE CASCADE`).

## Entity diagram

```mermaid
erDiagram
    meetings ||--o{ utterances : has
    meetings ||--o{ chunks : has
    meetings ||--o{ decisions : has
    meetings ||--o{ action_items : has
    conversations ||--o{ messages : has
    messages ||--o| query_traces : "logged as"

    meetings { uuid id PK
               text title
               text status
               text summary }
    utterances { uuid id PK
                 uuid meeting_id FK
                 int seq
                 text speaker
                 real start_s
                 text text }
    chunks { uuid id PK
             uuid meeting_id FK
             int first_seq
             int last_seq
             vector embedding
             tsvector tsv }
    decisions { uuid id PK
                uuid meeting_id FK
                text text
                int_array source_seqs }
    action_items { uuid id PK
                   uuid meeting_id FK
                   text task
                   text owner
                   text status }
    conversations { uuid id PK
                    uuid_array scope_meeting_ids }
    messages { uuid id PK
               uuid conversation_id FK
               text role
               text content
               jsonb citations }
    query_traces { uuid id PK
                   uuid message_id FK
                   text route
                   jsonb retrieved }
```

## Tables

```sql
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TYPE meeting_status     AS ENUM ('processing', 'ready', 'failed');
CREATE TYPE source_format      AS ENUM ('txt', 'vtt');
CREATE TYPE action_item_status AS ENUM ('open', 'done', 'dismissed');
CREATE TYPE message_role       AS ENUM ('user', 'assistant');
CREATE TYPE summary_status     AS ENUM ('pending', 'ready', 'failed');

-- One uploaded transcript
CREATE TABLE meetings (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    title              text NOT NULL,
    meeting_date       date,
    source_filename    text NOT NULL,
    source_format      source_format NOT NULL,
    status             meeting_status NOT NULL DEFAULT 'processing',
    error              text,                      -- set when status = 'failed'
    duration_s         real NOT NULL,
    summary            text,                      -- filled by extraction
    topics             text[] NOT NULL DEFAULT '{}',
    extraction_version text,                      -- prompt version that produced summary/outcomes
    summary_status     summary_status NOT NULL DEFAULT 'pending',  -- written after `ready`; failed = retry
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now()
);

-- One line of the transcript. Citations point here via (meeting_id, seq).
CREATE TABLE utterances (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    meeting_id uuid NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    seq        int  NOT NULL,                     -- 0-based order within the meeting
    speaker    text NOT NULL,
    start_s    real NOT NULL,
    end_s      real,
    text       text NOT NULL,
    UNIQUE (meeting_id, seq)
);
CREATE INDEX ix_utterances_meeting_speaker ON utterances (meeting_id, speaker);

-- Retrieval unit: a window of consecutive utterances (ADR 0001)
CREATE TABLE chunks (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    meeting_id      uuid NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    first_seq       int  NOT NULL,
    last_seq        int  NOT NULL,
    speakers        text[] NOT NULL,
    start_s         real NOT NULL,
    end_s           real NOT NULL,
    text            text NOT NULL,                -- utterances joined, without the header
    embedding       vector(384) NOT NULL,         -- embedded from header + text (ADR 0002)
    embedding_model text NOT NULL,                -- to detect when re-indexing is needed
    tsv             tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED
);
CREATE INDEX ix_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX ix_chunks_tsv       ON chunks USING gin (tsv);
CREATE INDEX ix_chunks_speakers  ON chunks USING gin (speakers);
CREATE INDEX ix_chunks_meeting   ON chunks (meeting_id);

-- Extracted at ingest (ADR 0006)
CREATE TABLE decisions (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    meeting_id  uuid NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    text        text NOT NULL,
    made_by     text[] NOT NULL DEFAULT '{}',
    source_seqs int[]  NOT NULL CHECK (cardinality(source_seqs) > 0),  -- must cite
    start_s     real   NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_decisions_meeting_id ON decisions (meeting_id);

CREATE TABLE action_items (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    meeting_id  uuid NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    task        text NOT NULL,
    owner       text,                             -- null when no owner was named
    due_text    text,                             -- as said: "by Thursday"
    status      action_item_status NOT NULL DEFAULT 'open',
    source_seqs int[] NOT NULL CHECK (cardinality(source_seqs) > 0),
    start_s     real  NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_action_items_meeting_id   ON action_items (meeting_id);
CREATE INDEX ix_action_items_owner_status ON action_items (owner, status);

-- Chat
CREATE TABLE conversations (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    title             text NOT NULL,              -- first question, truncated
    scope_meeting_ids uuid[],                     -- null = all meetings
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now()   -- last message; the list is ordered by it
);
CREATE INDEX ix_conversations_updated ON conversations (updated_at, id);

CREATE TABLE messages (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    position        int  NOT NULL,                -- order; a question and its answer share created_at
    role            message_role NOT NULL,
    content         text NOT NULL,
    citations       jsonb,                        -- assistant only: [{label, meeting_id, seq, speaker, start_s, quote}]
    answered        boolean,                      -- assistant only: false = "not discussed"
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (conversation_id, position)            -- also the index for reading a conversation in order
);

-- Observability: one row per answered question, saved in the same transaction as the answer
CREATE TABLE query_traces (
    id             uuid PRIMARY KEY,              -- = trace_id in the `done` event
    message_id     uuid NOT NULL REFERENCES messages(id) ON DELETE CASCADE,  -- the answer
    standalone_q   text NOT NULL,                 -- after rewriting follow-ups (the question is the message before)
    route          text NOT NULL,
    filters        jsonb NOT NULL,                -- {"meeting_ids": [...], "speaker": "Bob" | null}
    retrieved      jsonb NOT NULL,                -- search hits: [{rank, chunk_id, meeting_id, rrf_score}]
    outcome_lines  int NOT NULL,                  -- lines taken from stored decisions / action items
    context_lines  int NOT NULL,                  -- every line the answer model was given
    models         jsonb NOT NULL,                -- {"answer": "gemini-3.5-flash" | "qwen2.5:3b" | null (not called)}
    latency_ms     jsonb NOT NULL,                -- {"route": 210, "retrieve": 35, "generate": 2900, "total": 3180}
    answered       boolean NOT NULL,
    citations      int NOT NULL,                  -- valid citations
    invalid_citations int NOT NULL,               -- guardrail: markers removed
    created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_query_traces_message_id ON query_traces (message_id);
CREATE INDEX ix_query_traces_created_at ON query_traces (created_at);
```

## Design notes

- **Citations use `(meeting_id, seq)`**, not utterance UUIDs. They're short, stable and ordered, so
  "jump to line" is a simple lookup. Trade-off: `source_seqs int[]` has no foreign key. That's acceptable because
  utterances are never edited and are deleted together with their meeting.
- **No `speakers` table.** Speaker names are text on utterances. Talk time is a `GROUP BY speaker` query.
  Add a table when speakers need identity across meetings.
- **`tsv` is a generated column**, so keyword search can never get out of sync with the text.
- **`embedding_model` per chunk** makes re-indexing after a model change detectable and safe.
- **Traces are deleted with their conversation** (`ON DELETE CASCADE`): they hold the rewritten
  question, so "forget this conversation" has to remove them too. No transcript text is stored in a trace.
- **Not traced yet:** the router's model, token counts and cost (every model used is free: ADR 0010).
- **No users table.** Single workspace for now; adding auth means an `owner_id` on `meetings` and `conversations`.
