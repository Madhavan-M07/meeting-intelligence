"""LLM judge for answer quality (ADR 0007): faithfulness, citation accuracy, correctness.

The judge splits an answer into claims and checks each one against the lines the answer model
was given, and the whole answer against the reference answer. Its reply is a JSON-schema reply,
checked here; a malformed one raises JudgeError rather than being guessed at.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from app.ai.answering import label_lines
from app.domain.answer import ContextLine
from app.domain.chat import ChatMessage, Role

JUDGE_VERSION = "judge_v1"
JUDGE_PROMPT = Path(__file__).parent / "prompts" / f"{JUDGE_VERSION}.md"
MIN_SCORE, MAX_SCORE = 1, 5

JUDGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "claim": {"type": "string"},
                    "cited": {"type": "array", "items": {"type": "string"}},
                    "supported_by_cited": {"type": "boolean"},
                    "supported_by_context": {"type": "boolean"},
                },
                "required": ["claim", "cited", "supported_by_cited", "supported_by_context"],
            },
        },
        "correctness": {"type": "integer", "minimum": MIN_SCORE, "maximum": MAX_SCORE},
        "reason": {"type": "string"},
    },
    "required": ["claims", "correctness", "reason"],
}


class JudgeError(ValueError):
    """The judge's reply does not match the schema."""


class JsonModel(Protocol):
    async def generate_json(
        self, system: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any]
    ) -> dict[str, Any]: ...


@dataclass(frozen=True, slots=True)
class ClaimVerdict:
    claim: str
    cited: tuple[str, ...]
    supported_by_cited: bool
    supported_by_context: bool


@dataclass(frozen=True, slots=True)
class Verdict:
    claims: tuple[ClaimVerdict, ...]
    correctness: int  # 1-5 against the reference answer
    reason: str

    @property
    def faithfulness(self) -> float | None:
        """Share of claims supported by the given lines. None: the answer makes no claims."""
        if not self.claims:
            return None
        return sum(c.supported_by_context for c in self.claims) / len(self.claims)

    @property
    def citation_accuracy(self) -> float | None:
        """Share of cited claims whose cited lines support them. None: nothing was cited."""
        cited = [c for c in self.claims if c.cited]
        if not cited:
            return None
        return sum(c.supported_by_cited for c in cited) / len(cited)


def judge_input(
    question: str, reference: str, lines: Sequence[ContextLine], answer: str
) -> list[ChatMessage]:
    content = (
        f"<context>\n{label_lines(lines)}\n</context>\n\n"
        f"<question>\n{question}\n</question>\n\n"
        f"<reference>\n{reference}\n</reference>\n\n"
        f"<answer>\n{answer}\n</answer>"
    )
    return [ChatMessage(Role.USER, content)]


def parse_verdict(reply: Mapping[str, Any]) -> Verdict:
    try:
        claims = tuple(
            ClaimVerdict(
                claim=_text(c["claim"]),
                cited=tuple(_text(label) for label in c["cited"]),
                supported_by_cited=_flag(c["supported_by_cited"]),
                supported_by_context=_flag(c["supported_by_context"]),
            )
            for c in reply["claims"]
        )
        correctness = reply["correctness"]
        reason = _text(reply["reason"])
    except (KeyError, TypeError) as error:
        raise JudgeError(f"malformed verdict: {error!r}") from error
    if not isinstance(correctness, int) or not MIN_SCORE <= correctness <= MAX_SCORE:
        raise JudgeError(f"correctness out of range: {correctness!r}")
    return Verdict(claims, correctness, reason)


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError(f"expected text, got {value!r}")
    return value


def _flag(value: object) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"expected true/false, got {value!r}")
    return value


class Judge:
    def __init__(self, model: JsonModel) -> None:
        self._model = model
        self._prompt = JUDGE_PROMPT.read_text(encoding="utf-8").strip()

    async def grade(
        self, question: str, reference: str, lines: Sequence[ContextLine], answer: str
    ) -> Verdict:
        """Raises JudgeError on a malformed reply, ModelCallError if the model fails."""
        reply = await self._model.generate_json(
            self._prompt, judge_input(question, reference, lines, answer), JUDGE_SCHEMA
        )
        return parse_verdict(reply)
