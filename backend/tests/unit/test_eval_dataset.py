import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from app.domain.routing import Route
from evals.dataset import EVAL_DATA_DIR, QUESTIONS_FILE, GoldSetError, load_gold_set

MIN_QUESTIONS = 25  # ADR 0007: ~25-30 questions


def test_gold_set_loads_and_every_label_matches_a_transcript_line() -> None:
    gold = load_gold_set()

    assert len(gold.questions) >= MIN_QUESTIONS
    assert {q.route for q in gold.questions} == set(Route)
    assert any(not q.answerable for q in gold.questions)
    assert any(len({e.meeting for e in q.evidence}) > 1 for q in gold.questions)
    assert gold.decisions
    assert gold.action_items


def test_timestamps_resolve_to_the_stored_line_numbers() -> None:
    gold = load_gold_set()
    by_id = {q.id: q for q in gold.questions}

    # "[00:02:27] Priya: Let's make a decision then..." is the 17th line of the beta sync
    assert [(e.meeting, e.seq) for e in by_id["q05"].evidence] == [("beta", 16), ("beta", 17)]
    # VTT cues 1-3 are merged into one turn, so 00:00:41 is the 5th utterance
    assert [(e.meeting, e.seq) for e in by_id["q18"].evidence] == [
        ("onboarding", 1),
        ("onboarding", 4),
    ]


def _write_questions(tmp_path: Path, change: dict[str, Any]) -> Path:
    data = json.loads((EVAL_DATA_DIR / QUESTIONS_FILE).read_text(encoding="utf-8"))
    data["questions"][0] |= change
    shutil.copytree(EVAL_DATA_DIR, tmp_path, dirs_exist_ok=True)
    (tmp_path / QUESTIONS_FILE).write_text(json.dumps(data), encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"evidence": [{"meeting": "beta", "at": "00:00:22"}]}, "no single line starts at"),
        ({"evidence": [{"meeting": "q1", "at": "00:00:15"}]}, "outside the question's scope"),
        ({"speaker": "Marco"}, "not in the scoped meetings"),
        ({"answerable": False}, "need evidence"),
        ({"id": "q02"}, "duplicate ids"),
    ],
)
def test_bad_labels_are_rejected(tmp_path: Path, change: dict[str, Any], message: str) -> None:
    with pytest.raises(GoldSetError, match=message):
        load_gold_set(_write_questions(tmp_path, change))
