"""The golden eval set (ADR 0007): labelled questions and outcomes over the sample transcripts.

Labels name evidence by the timestamp printed in the transcript ("00:02:27", seconds rounded
down), so they are easy to check by eye. Loading resolves each one to the utterance `seq` the
app stores, using the app's own parser, and rejects any label that does not match a real line.
"""

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.domain.routing import Route
from app.domain.transcript import Transcript
from app.ingestion.parsing import parse_clock
from app.ingestion.transcript_parser import parse_transcript

EVAL_DATA_DIR = Path(__file__).parent / "data"
SAMPLE_TRANSCRIPTS_DIR = Path(__file__).resolve().parents[2] / "data" / "sample-transcripts"
QUESTIONS_FILE = "questions.json"
OUTCOMES_FILE = "outcomes.json"


class GoldSetError(ValueError):
    """A label in the golden set does not match the transcripts."""


@dataclass(frozen=True, slots=True)
class SampleMeeting:
    key: str  # short name used in the labels, e.g. "beta"
    filename: str
    transcript: Transcript


@dataclass(frozen=True, slots=True)
class Evidence:
    """One transcript line that holds (part of) the answer."""

    meeting: str
    seq: int


@dataclass(frozen=True, slots=True)
class GoldQuestion:
    id: str
    question: str
    scope: tuple[str, ...]  # meeting keys the question is asked about; empty means all
    route: Route
    speaker: str | None
    answerable: bool
    evidence: tuple[Evidence, ...]
    reference_answer: str


@dataclass(frozen=True, slots=True)
class GoldDecision:
    id: str
    meeting: str
    text: str
    evidence: tuple[Evidence, ...]


@dataclass(frozen=True, slots=True)
class GoldActionItem:
    id: str
    meeting: str
    owner: str
    task: str
    due: str | None
    evidence: tuple[Evidence, ...]


@dataclass(frozen=True, slots=True)
class GoldSet:
    meetings: dict[str, SampleMeeting]
    questions: tuple[GoldQuestion, ...]
    decisions: tuple[GoldDecision, ...]
    action_items: tuple[GoldActionItem, ...]


def load_gold_set(
    data_dir: Path = EVAL_DATA_DIR, transcripts_dir: Path = SAMPLE_TRANSCRIPTS_DIR
) -> GoldSet:
    """Load and check the golden set. Raises GoldSetError on any label that does not fit."""
    questions_raw = _read_json(data_dir / QUESTIONS_FILE)
    outcomes_raw = _read_json(data_dir / OUTCOMES_FILE)

    meetings = {
        key: SampleMeeting(key, filename, _parse(transcripts_dir / filename))
        for key, filename in questions_raw["meetings"].items()
    }
    questions = tuple(_question(raw, meetings) for raw in questions_raw["questions"])
    decisions, action_items = _outcomes(outcomes_raw["meetings"], meetings)

    _check_unique_ids([q.id for q in questions] + [d.id for d in decisions])
    _check_unique_ids([a.id for a in action_items])
    return GoldSet(meetings, questions, decisions, action_items)


def _read_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as file:
        data: dict[str, Any] = json.load(file)
    return data


def _parse(path: Path) -> Transcript:
    return parse_transcript(path.read_bytes(), path.name)


def _question(raw: dict[str, Any], meetings: dict[str, SampleMeeting]) -> GoldQuestion:
    qid = raw["id"]
    scope = tuple(raw["scope"])
    for key in scope:
        _meeting(key, meetings, qid)
    evidence = tuple(
        _evidence(item["meeting"], item["at"], meetings, qid) for item in raw["evidence"]
    )
    question = GoldQuestion(
        id=qid,
        question=raw["question"],
        scope=scope,
        route=Route(raw["route"]),
        speaker=raw["speaker"],
        answerable=raw["answerable"],
        evidence=evidence,
        reference_answer=raw["reference_answer"],
    )
    _check_question(question, meetings)
    return question


def _check_question(q: GoldQuestion, meetings: dict[str, SampleMeeting]) -> None:
    if q.answerable != bool(q.evidence):
        raise GoldSetError(f"{q.id}: answerable questions need evidence, unanswerable ones none")
    if q.scope and any(e.meeting not in q.scope for e in q.evidence):
        raise GoldSetError(f"{q.id}: evidence outside the question's scope")
    in_scope = [meetings[key] for key in q.scope] or list(meetings.values())
    if q.speaker is not None and all(q.speaker not in m.transcript.speakers for m in in_scope):
        raise GoldSetError(f"{q.id}: speaker {q.speaker!r} is not in the scoped meetings")


def _outcomes(
    raw_meetings: dict[str, Any], meetings: dict[str, SampleMeeting]
) -> tuple[tuple[GoldDecision, ...], tuple[GoldActionItem, ...]]:
    decisions: list[GoldDecision] = []
    action_items: list[GoldActionItem] = []
    for key, raw in raw_meetings.items():
        meeting = _meeting(key, meetings, "outcomes")
        for d in raw["decisions"]:
            evidence = tuple(_evidence(key, at, meetings, d["id"]) for at in d["evidence"])
            decisions.append(GoldDecision(d["id"], key, d["text"], evidence))
        for a in raw["action_items"]:
            if a["owner"] not in meeting.transcript.speakers:
                raise GoldSetError(f"{a['id']}: owner {a['owner']!r} is not in {key}")
            evidence = tuple(_evidence(key, at, meetings, a["id"]) for at in a["evidence"])
            action_items.append(
                GoldActionItem(a["id"], key, a["owner"], a["task"], a["due"], evidence)
            )
    return tuple(decisions), tuple(action_items)


def _meeting(key: str, meetings: dict[str, SampleMeeting], label: str) -> SampleMeeting:
    if key not in meetings:
        raise GoldSetError(f"{label}: unknown meeting {key!r}")
    return meetings[key]


def _evidence(key: str, at: str, meetings: dict[str, SampleMeeting], label: str) -> Evidence:
    """Resolve 'HH:MM:SS' to the seq of the utterance that starts in that second."""
    seconds = parse_clock(at)
    if seconds is None:
        raise GoldSetError(f"{label}: invalid timestamp {at!r}")
    matches = [
        u.seq
        for u in _meeting(key, meetings, label).transcript.utterances
        if math.floor(u.start_s) == seconds
    ]
    if len(matches) != 1:
        raise GoldSetError(f"{label}: no single line starts at {at} in {key}")
    return Evidence(key, matches[0])


def _check_unique_ids(ids: list[str]) -> None:
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise GoldSetError(f"duplicate ids: {', '.join(duplicates)}")
