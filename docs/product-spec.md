# Product spec

What the user puts in, what they get out, and what they see.
API shapes are in [api.md](api.md); tables are in [data-model.md](data-model.md).

## 1. Input: what the user uploads

| Format | Extension | Example | Typical source |
|---|---|---|---|
| **Canonical text** | `.txt` | `[00:12:22] Priya: Let's ship the beta on Friday.` | Hand-written, or exported from other tools |
| **WebVTT** with speakers | `.vtt` | `00:12:22.000 --> 00:12:25.500`<br>`<v Priya>Let's ship the beta on Friday.</v>` | Microsoft Teams, Zoom, Google Meet exports |
| Audio | `.mp3` `.wav` `.m4a` (≤ 15 MB) | A recorded meeting | Transcribed by Gemini into a draft canonical transcript with speakers (or, when Gemini is unavailable, by a local Whisper model without speakers); the user reviews it, then it is uploaded like a `.txt` (ADR 0011) |

**Canonical `.txt` rules**
- One utterance per line: `[HH:MM:SS] Speaker Name: text` (`[MM:SS]` is also accepted).
- Lines without a timestamp are treated as continuations of the previous utterance.
- Timestamps must not go backwards.

**WebVTT rules**
- The speaker comes from the `<v Name>` tag, or from a `Name: ` prefix in the cue text (Zoom style).
- Cues without any speaker are rejected; speaker labels are required.
- Consecutive cues from the same speaker with a gap of 2 s or less are merged into one utterance
  (Teams splits one speaker turn into many short cues). An utterance is a speaker turn in every format.
- `NOTE` / `STYLE` / `REGION` blocks and formatting tags (`<i>`, `<c>`) are ignored.

**Limits:** UTF-8 text, max **5 MB**, max **20,000 utterances** per file.
**Optional fields with the upload:** `title` (defaults to the file name), `meeting_date` (the upload form
fills it in from a YYYY-MM-DD date in the file name; the user can change or clear it).

**Invalid files** are rejected immediately with the line numbers that failed, e.g.
*"Line 14: missing timestamp. Line 30: timestamp goes backwards."* Nothing is stored.

## 2. Output: what the user gets

For each meeting, generated once when it is uploaded:

| Output | How it is made | Example |
|---|---|---|
| Clean transcript | Parser | Speaker-coloured lines with timestamps |
| Stats | SQL, no AI | Duration, speakers, talk time per speaker (%) |
| **Summary** + key topics | LLM, at ingest | "Team agreed on a Friday beta launch; QA capacity is the main risk." |
| **Decisions** | LLM, at ingest | "Ship beta on Friday" · Priya, Bob · 00:12:22 |
| **Action items** | LLM, at ingest | "Prepare QA test plan" · owner: Bob · due: Thursday · open |

On demand, per question:

| Output | Example |
|---|---|
| **Answer** that streams in, with **citation chips** | "The team decided to ship on Friday [Priya · 00:12:22], but Bob raised QA capacity [Bob · 00:12:31]." |
| **"Not discussed"** answer | "This wasn't discussed in the selected meetings." (no guessing) |

Every AI-generated sentence that states a fact links to the transcript line it came from.

## 3. Screens

Five screens behind a sidebar (collapsible; a drawer on small screens). Light and dark theme.
Which meeting a chat is about is always on screen: a meeting's chats are scoped to it and say so.

### 3.1 Dashboard (home): one meeting at a time
- Workspace stats: meetings, ready to ask, time analysed, speakers.
- "Talking about: [meeting ▾]": a searchable picker over all meetings (with their chat counts) and a link to
  the Meetings page. The choice is in the URL (`?m=<id>`) and remembered; the default is the newest meeting.
- Upload transcript (opens the dropzone; `?upload=1`): the new meeting becomes the one talked about.
- Left: AI briefing, live: stored → indexing → summary being written (elapsed time), then summary, key topics,
  speakers with talk time, the meeting ID (copyable) and a link to the full transcript (3.3). A failed
  summary can be written again.
- Right: chat about that meeting only ("Answers come only from …"), with its earlier chats to reopen. It is
  the same remembered chat as on the meeting's own page. Questions across meetings go to Ask AI (3.4).

### 3.2 Meetings
- Every meeting, newest first, with "Load more" and a title search (`?q=`; the top bar's search opens it).
- Each row: title, date, duration, speakers, status badge (`Processing…` / `Ready` / `Failed` + reason),
  a two-line summary preview, the number of saved chats about it, and actions **Chat** (the dashboard,
  talking about it) and **Transcript** (3.3).

### 3.3 Meeting detail

```
┌─────────────────────────────────────────────┬──────────────────────────────┐
│ Title · date · speakers · status            │ Ask                          │
│                                             │                              │
│ [Summary] [Decisions] [Action items] [Spkrs]│  Q: Who agreed to testing?   │
│                                             │  A: Bob agreed to finish     │
│ Transcript                                  │     testing by Thursday      │
│ 00:12:22  Priya  Let's ship…                │     [Bob · 00:12:31]         │
│ 00:12:31  Bob    Agreed, but…  (highlighted)│                              │
│                                             │  [ask a question…]      [→]  │
└─────────────────────────────────────────────┴──────────────────────────────┘
```
- Overview cards: summary + key topics, decisions, action items (owner, due), speakers with talk time.
- Transcript with timestamps and speaker tags; search within the transcript.
- Ask panel scoped to this meeting: streaming answer, citation chips, "not discussed" state, follow-up questions.
- Clicking a citation chip, decision or action item scrolls the transcript to that line and highlights it.

### 3.4 Ask AI
- The chat panel of 3.3 across all ready meetings, with suggested questions.
- Citation chips and "Jump to timestamp" open the cited meeting at that line (`/meetings/{id}?line={seq}`).

### 3.5 Memory
- What the assistant remembers, as four kinds of memory with live numbers: short-term (the current chat's recent
  messages), episodic (saved conversations), semantic (knowledge from meetings), long-term (everything in Postgres).
- Conversations: search, read with citation chips, continue in Ask AI, or forget (with confirmation).
- Knowledge: people across meetings; decisions, action items and topics arrive with outcome extraction.
- Analytics: usage numbers; answer quality, latency and model usage arrive with query traces.

## 4. Out of scope for now

Authentication and multiple users (single workspace), editing transcripts, live meeting capture,
languages other than English, calendar or Slack integrations.
Also not built yet: deleting meetings, an action-item board (mark done / dismiss),
audio playback, sharing and exporting.
