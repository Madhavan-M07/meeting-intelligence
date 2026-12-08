"""Meeting summary (ADR 0006): one JSON-schema LLM call over the transcript, after indexing.

The model's reply is never trusted as-is: text is trimmed and capped, topics are de-duplicated
and limited, and an empty summary means "no summary" instead of an empty one being stored.
"""

from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from app.ai.prompts import load_prompt
from app.domain.chat import ChatMessage, Role
from app.domain.meeting import MeetingSummary
from app.domain.transcript import Utterance, format_clock

PROMPT = "summary_v1"
# ~6k tokens: fits the local model's 8k context with the prompt and reply (ADR 0010).
# Longer meetings are summarised from their beginning; the input says so.
MAX_INPUT_CHARS = 24_000
# Caps on what is stored, in case the model ignores the prompt's limits.
MAX_SUMMARY_CHARS = 800
MAX_TOPICS = 5
MAX_TOPIC_CHARS = 40

SUMMARY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "topics": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "topics"],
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
        return parse_summary_reply(reply)


def build_summary_input(utterances: Sequence[Utterance], max_chars: int = MAX_INPUT_CHARS) -> str:
    """The transcript as `[HH:MM:SS] Speaker: text` lines, cut at `max_chars`."""
    lines: list[str] = []
    used = 0
    for u in utterances:
        line = f"[{format_clock(u.start_s)}] {u.speaker}: {u.text}"
        if used + len(line) > max_chars:
            lines.append("(The transcript continues; only the part above is included.)")
            break
        lines.append(line)
        used += len(line) + 1
    return "<transcript>\n" + "\n".join(lines) + "\n</transcript>"


def parse_summary_reply(reply: Mapping[str, Any]) -> MeetingSummary | None:
    """The usable part of the model's JSON, or None if it has no summary."""
    text = reply.get("summary")
    if not isinstance(text, str) or not text.strip():
        return None
    summary = _cap(" ".join(text.split()), MAX_SUMMARY_CHARS)

    topics: list[str] = []
    raw_topics = reply.get("topics")
    for item in raw_topics if isinstance(raw_topics, list) else []:
        if not isinstance(item, str) or not item.strip():
            continue
        topic = _cap(" ".join(item.split()), MAX_TOPIC_CHARS)
        if topic.casefold() not in (t.casefold() for t in topics):
            topics.append(topic)
        if len(topics) == MAX_TOPICS:
            break
    return MeetingSummary(summary, tuple(topics))


def _cap(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
