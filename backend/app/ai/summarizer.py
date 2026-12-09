"""Meeting outcomes (ADR 0006): one JSON-schema LLM call over the transcript, after indexing,
that writes the summary and topics and extracts the decisions and action items (call B1).

The model's reply is never trusted as-is:
- text is trimmed and capped, topics are de-duplicated and limited;
- an empty summary means "no summary" instead of an empty one being stored;
- a decision or action item keeps only source lines that exist in the transcript, and is dropped
  if none are left (every outcome must cite where it came from);
- names are kept only if they are speakers of the meeting (an unknown owner becomes None).
"""

from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from app.ai.prompts import load_prompt
from app.domain.chat import ChatMessage, Role
from app.domain.meeting import MeetingSummary
from app.domain.outcomes import NewActionItem, NewDecision
from app.domain.transcript import Utterance, format_clock

PROMPT = "summary_v2"
# ~6k tokens: fits the local model's 8k context with the prompt and reply (ADR 0010).
# Longer meetings are summarised from their beginning; the input says so.
MAX_INPUT_CHARS = 24_000
# Caps on what is stored, in case the model ignores the prompt's limits.
MAX_SUMMARY_CHARS = 800
MAX_TOPICS = 5
MAX_TOPIC_CHARS = 40
MAX_OUTCOMES = 30  # per kind, per meeting
MAX_OUTCOME_CHARS = 300
MAX_DUE_CHARS = 60

_SOURCE_SEQS: dict[str, Any] = {"type": "array", "items": {"type": "integer"}}
SUMMARY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "topics": {"type": "array", "items": {"type": "string"}},
        "decisions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "made_by": {"type": "array", "items": {"type": "string"}},
                    "source_seqs": _SOURCE_SEQS,
                },
                "required": ["text", "made_by", "source_seqs"],
            },
        },
        "action_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "task": {"type": "string"},
                    "owner": {"type": ["string", "null"]},
                    "due_text": {"type": ["string", "null"]},
                    "source_seqs": _SOURCE_SEQS,
                },
                "required": ["task", "owner", "due_text", "source_seqs"],
            },
        },
    },
    "required": ["summary", "topics", "decisions", "action_items"],
}


class JsonModel(Protocol):
    async def generate_json(
        self, system: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any]
    ) -> dict[str, Any]: ...


class MeetingSummarizer:
    def __init__(self, llm: JsonModel) -> None:
        self._llm = llm

    @property
    def version(self) -> str:
        return PROMPT

    async def summarize(self, utterances: Sequence[Utterance]) -> MeetingSummary | None:
        """Raises DependencyUnavailableError when no model answers."""
        message = ChatMessage(Role.USER, build_summary_input(utterances))
        reply = await self._llm.generate_json(load_prompt(PROMPT), [message], SUMMARY_SCHEMA)
        return parse_summary_reply(reply, utterances)


def build_summary_input(utterances: Sequence[Utterance], max_chars: int = MAX_INPUT_CHARS) -> str:
    """The transcript as `[seq] (HH:MM:SS) Speaker: text` lines, cut at `max_chars`."""
    lines: list[str] = []
    used = 0
    for u in utterances:
        line = f"[{u.seq}] ({format_clock(u.start_s)}) {u.speaker}: {u.text}"
        if used + len(line) > max_chars:
            lines.append("(The transcript continues; only the part above is included.)")
            break
        lines.append(line)
        used += len(line) + 1
    return "<transcript>\n" + "\n".join(lines) + "\n</transcript>"


def parse_summary_reply(
    reply: Mapping[str, Any], utterances: Sequence[Utterance]
) -> MeetingSummary | None:
    """The usable part of the model's JSON, or None if it has no summary."""
    text = reply.get("summary")
    if not isinstance(text, str) or not text.strip():
        return None
    transcript = _Transcript(utterances)
    return MeetingSummary(
        text=_cap(_clean(text), MAX_SUMMARY_CHARS),
        topics=_topics(reply.get("topics")),
        decisions=tuple(
            d for raw in _items(reply.get("decisions")) if (d := _decision(raw, transcript))
        ),
        action_items=tuple(
            a for raw in _items(reply.get("action_items")) if (a := _action_item(raw, transcript))
        ),
    )


class _Transcript:
    """What the guardrails check against: real line numbers and real speaker names."""

    def __init__(self, utterances: Sequence[Utterance]) -> None:
        self.start_by_seq = {u.seq: u.start_s for u in utterances}
        self.speakers = {u.speaker.casefold(): u.speaker for u in utterances}

    def sources(self, raw: object) -> tuple[int, ...]:
        """The cited line numbers that exist, de-duplicated and in order."""
        if not isinstance(raw, list):
            return ()
        valid = {s for s in raw if isinstance(s, int) and not isinstance(s, bool)}
        return tuple(sorted(valid & self.start_by_seq.keys()))

    def speaker(self, name: object) -> str | None:
        """The speaker's name as written in the transcript, or None if not a speaker."""
        return self.speakers.get(_clean(name).casefold()) if isinstance(name, str) else None


def _decision(raw: Mapping[str, Any], transcript: _Transcript) -> NewDecision | None:
    text, seqs = raw.get("text"), transcript.sources(raw.get("source_seqs"))
    if not isinstance(text, str) or not text.strip() or not seqs:
        return None
    made_by_raw = raw.get("made_by")
    names = [transcript.speaker(n) for n in made_by_raw] if isinstance(made_by_raw, list) else []
    made_by = tuple(dict.fromkeys(n for n in names if n is not None))
    return NewDecision(
        _cap(_clean(text), MAX_OUTCOME_CHARS), made_by, seqs, transcript.start_by_seq[seqs[0]]
    )


def _action_item(raw: Mapping[str, Any], transcript: _Transcript) -> NewActionItem | None:
    task, seqs = raw.get("task"), transcript.sources(raw.get("source_seqs"))
    if not isinstance(task, str) or not task.strip() or not seqs:
        return None
    due = raw.get("due_text")
    return NewActionItem(
        task=_cap(_clean(task), MAX_OUTCOME_CHARS),
        owner=transcript.speaker(raw.get("owner")),
        due_text=_cap(_clean(due), MAX_DUE_CHARS) if isinstance(due, str) and due.strip() else None,
        source_seqs=seqs,
        start_s=transcript.start_by_seq[seqs[0]],
    )


def _items(raw: object) -> list[Mapping[str, Any]]:
    items = raw if isinstance(raw, list) else []
    return [item for item in items if isinstance(item, Mapping)][:MAX_OUTCOMES]


def _topics(raw: object) -> tuple[str, ...]:
    topics: list[str] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, str) or not item.strip():
            continue
        topic = _cap(_clean(item), MAX_TOPIC_CHARS)
        if topic.casefold() not in (t.casefold() for t in topics):
            topics.append(topic)
        if len(topics) == MAX_TOPICS:
            break
    return tuple(topics)


def _clean(text: str) -> str:
    return " ".join(text.split())


def _cap(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
