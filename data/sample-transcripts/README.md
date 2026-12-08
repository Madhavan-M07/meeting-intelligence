# Sample transcripts

Demo data and the basis for the eval set. A connected storyline across three meetings:

| File | Date | Speakers | What it tests |
|---|---|---|---|
| `2026-11-30-beta-launch-sync.txt` | Mon Nov 30 | Priya, Chen, Bob, Sara | Decisions with conditions, 6 action items, a ticket ID (JIRA-142) for keyword search, continuation line, `[laughs]` aside |
| `2026-12-02-q1-planning.txt` | Wed Dec 2 | Aisha, Priya, Chen, Marco | **Changes a decision from Nov 30** (beta moves to Monday Dec 7): questions across meetings; pricing (not discussed on Nov 30) |
| `2026-12-03-onboarding-design-review.vtt` | Thu Dec 3 | Sara, Priya, Bob | Teams-style WebVTT: voice tags and consecutive short cues that get merged into speaker turns |
| `invalid/broken-example.txt` | | | Must be rejected with line numbers: text before the first timestamp, missing speaker, backwards timestamp, invalid timestamp |

Example questions these support:
- "When is the beta launching?" (the answer changed between meetings)
- "What are Chen's action items?" (spans two meetings)
- "Why was the beta delayed?"
- "What did Bob say about QA?"
- "Was pricing discussed in the beta launch sync?" (no: "not discussed")
- "Which onboarding option was chosen and why?"
