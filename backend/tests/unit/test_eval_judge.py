from collections.abc import Mapping, Sequence
from typing import Any
from uuid import uuid4

import pytest

from app.domain.answer import ContextLine
from app.domain.chat import ChatMessage
from evals.judge import ClaimVerdict, Judge, JudgeError, Verdict, parse_verdict

LINE = ContextLine("S1", uuid4(), "Beta sync", 9, "Bob", 87.0, "QA is tight.")


def _claim(cited: tuple[str, ...], by_cited: bool, by_context: bool) -> ClaimVerdict:
    return ClaimVerdict("a claim", cited, by_cited, by_context)


def test_faithfulness_and_citation_accuracy() -> None:
    verdict = Verdict(
        claims=(
            _claim(("S1",), True, True),
            _claim(("S2",), False, True),  # true, but cites the wrong line
            _claim((), False, False),  # uncited and unsupported
        ),
        correctness=4,
        reason="",
    )

    assert verdict.faithfulness == pytest.approx(2 / 3)
    assert verdict.citation_accuracy == pytest.approx(1 / 2)  # only the 2 cited claims count


def test_no_claims_or_no_citations_is_missing_not_zero() -> None:
    assert Verdict((), 1, "declined").faithfulness is None
    assert Verdict((_claim((), False, True),), 3, "").citation_accuracy is None


def test_parse_a_valid_reply() -> None:
    verdict = parse_verdict(
        {
            "claims": [
                {
                    "claim": "QA is tight",
                    "cited": ["S1"],
                    "supported_by_cited": True,
                    "supported_by_context": True,
                }
            ],
            "correctness": 5,
            "reason": "matches",
        }
    )

    assert verdict == Verdict((ClaimVerdict("QA is tight", ("S1",), True, True),), 5, "matches")


@pytest.mark.parametrize(
    "reply",
    [
        {"claims": [], "correctness": 6, "reason": ""},
        {"claims": [], "correctness": "5", "reason": ""},
        {"claims": [], "reason": ""},
        {
            "claims": [
                {
                    "claim": "x",
                    "cited": [],
                    "supported_by_cited": "yes",
                    "supported_by_context": True,
                }
            ],
            "correctness": 3,
            "reason": "",
        },
    ],
)
def test_malformed_replies_are_rejected(reply: dict[str, Any]) -> None:
    with pytest.raises(JudgeError):
        parse_verdict(reply)


class _FakeModel:
    def __init__(self) -> None:
        self.messages: Sequence[ChatMessage] = ()

    async def generate_json(
        self, system: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any]
    ) -> dict[str, Any]:
        self.messages = messages
        return {"claims": [], "correctness": 1, "reason": "declined"}


@pytest.mark.anyio
async def test_the_judge_sees_context_question_reference_and_answer() -> None:
    model = _FakeModel()

    verdict = await Judge(model).grade("How is QA?", "Tight.", [LINE], "QA is tight [S1].")

    assert verdict.correctness == 1
    content = model.messages[0].text
    assert "[S1] 00:01:27 Bob: QA is tight." in content
    assert "<question>\nHow is QA?\n</question>" in content
    assert "<reference>\nTight.\n</reference>" in content
    assert "<answer>\nQA is tight [S1].\n</answer>" in content
