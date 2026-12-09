"""Run the eval (ADR 0007) and print a metrics table.

    cd backend && uv run python -m evals.run                    # all stages (calls the LLM)
    cd backend && uv run python -m evals.run --retrieval-only   # search only: free, no LLM
    cd backend && uv run python -m evals.run --no-judge         # skip the answer-quality judge
    cd backend && uv run python -m evals.run --no-chat          # search + extraction only (3 calls)

Needs Postgres (`docker compose up -d db`). Uses its own database, `meetings_eval`, rebuilt on
every run. Each stage is measured on its own, so a drop points at the stage that caused it:

- retrieval: recall@5, precision@5, MRR, searching with each question's gold scope and speaker
- chat: every question goes once through the app's full chat pipeline (route, context, answer),
  after each sample meeting got its summary and outcomes from the app's own extraction;
  router accuracy and refusal correctness (unanswerable questions) come from that run
- extraction: the decisions and action items the app extracted for each sample meeting,
  against the hand labels (precision, recall, F1); matched when they cite a common line
- judge: an LLM grades each answer to an answerable question: faithfulness, citation accuracy,
  correctness against the reference answer. Gemini only, never the small fallback model.

Per-question details go to evals/results/ (not committed) for spot checks.
"""

import argparse
import asyncio
import json
import logging
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from app.ai.answering import NOT_COVERED_ANSWER, label_lines
from app.ai.embedder import FastEmbedEmbedder
from app.ai.errors import ModelCallError
from app.ai.fallback import FallbackLLMClient
from app.ai.gemini import GeminiClient
from app.ai.router import QuestionRouter
from app.ai.summarizer import MeetingSummarizer
from app.config import Settings, get_settings
from app.db.session import create_engine, create_session_factory
from app.db.unit_of_work import SqlUnitOfWork
from app.domain.answer import ContextLine
from app.domain.chunk import SearchFilters
from app.domain.errors import DependencyUnavailableError
from app.domain.outcomes import OutcomeSource
from app.domain.routing import RoutedQuestion
from app.retrieval.hybrid import HybridRetriever
from app.services.chat import ChatService, Done, Token
from app.services.ports import Embedder
from evals.dataset import GoldQuestion, GoldSet, load_gold_set
from evals.environment import (
    NoSummary,
    RecordingModel,
    eval_database_url,
    load_meetings,
    model_clients,
    reset_database,
)
from evals.judge import JUDGE_VERSION, Judge, JudgeError, Verdict
from evals.metrics import (
    ChunkSpan,
    GoldLine,
    K,
    Scores,
    hit_at_k,
    match_by_source,
    mean,
    precision_at_k,
    reciprocal_rank,
    relevance,
)

RESULTS_DIR = Path(__file__).parent / "results"


@dataclass(frozen=True, slots=True)
class Target:
    """ADR 0007 targets. `None`: tracked, no target yet."""

    minimum: float | None


CORRECTNESS = "correctness (1-5)"
CORRECTNESS_TARGET = 4.0  # ADR 0007: average >= 4; a single answer below it is listed
TARGETS = {
    f"recall@{K}": Target(0.85),
    f"precision@{K}": Target(None),
    "MRR": Target(None),
    "route accuracy": Target(0.90),
    "speaker accuracy": Target(None),
    "refusal correctness": Target(1.0),
    "faithfulness": Target(0.95),
    "citation accuracy": Target(0.90),
    CORRECTNESS: Target(CORRECTNESS_TARGET),
    # ADR 0006: F1 >= 0.80, recall matters most
    "decision precision": Target(None),
    "decision recall": Target(None),
    "decision F1": Target(0.80),
    "action item precision": Target(None),
    "action item recall": Target(None),
    "action item F1": Target(0.80),
}


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    meeting: str
    first_seq: int
    last_seq: int
    relevant: bool


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    id: str
    question: str
    hit: float
    precision: float
    reciprocal_rank: float
    gold: list[tuple[str, int]]
    retrieved: list[RetrievedChunk]


@dataclass(frozen=True, slots=True)
class ChatRun:
    """One question asked through the full chat pipeline. `error` is set if no model answered."""

    question: GoldQuestion
    routed: RoutedQuestion | None
    lines: tuple[ContextLine, ...]
    answer: str
    answered: bool  # the app's own verdict: at least one valid citation
    error: str | None = None

    @property
    def route_ok(self) -> bool:
        return self.routed is not None and self.routed.route == self.question.route

    @property
    def speaker_ok(self) -> bool:
        got = self.routed.speaker if self.routed else None
        return (got or "").casefold() == (self.question.speaker or "").casefold()


@dataclass(frozen=True, slots=True)
class JudgedAnswer:
    run: ChatRun
    verdict: Verdict | None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class ExtractionResult:
    """Extracted outcomes of one kind across the sample meetings, against the labels."""

    kind: str  # "decision" or "action item"
    scores: Scores
    missed: list[str]  # ids of labelled items nothing matched
    extra: list[str]  # extracted items that match no label, as "meeting: text"


@dataclass(slots=True)
class Report:
    retrieval: list[RetrievalResult] = field(default_factory=list)
    chat: list[ChatRun] = field(default_factory=list)
    judged: list[JudgedAnswer] = field(default_factory=list)
    extraction: list[ExtractionResult] = field(default_factory=list)
    models_answered: Counter[str] = field(default_factory=Counter)
    judge_answered: Counter[str] = field(default_factory=Counter)

    @property
    def unanswerable(self) -> list[ChatRun]:
        return [r for r in self.chat if not r.question.answerable and r.error is None]

    @property
    def verdicts(self) -> list[Verdict]:
        return [j.verdict for j in self.judged if j.verdict is not None]

    def metrics(self) -> dict[str, tuple[float | None, int]]:
        """Metric name -> (value, number of questions it is based on)."""
        routed = [r for r in self.chat if r.error is None]
        faithful = [v.faithfulness for v in self.verdicts if v.faithfulness is not None]
        cited = [v.citation_accuracy for v in self.verdicts if v.citation_accuracy is not None]
        correct = [float(v.correctness) for v in self.verdicts]
        return {
            f"recall@{K}": (mean([r.hit for r in self.retrieval]), len(self.retrieval)),
            f"precision@{K}": (mean([r.precision for r in self.retrieval]), len(self.retrieval)),
            "MRR": (mean([r.reciprocal_rank for r in self.retrieval]), len(self.retrieval)),
            "route accuracy": (_share([r.route_ok for r in routed]), len(routed)),
            "speaker accuracy": (_share([r.speaker_ok for r in routed]), len(routed)),
            "refusal correctness": (
                _share([not r.answered for r in self.unanswerable]),
                len(self.unanswerable),
            ),
            "faithfulness": (mean(faithful), len(faithful)),
            "citation accuracy": (mean(cited), len(cited)),
            CORRECTNESS: (mean(correct), len(correct)),
            **self._extraction_metrics(),
        }

    def _extraction_metrics(self) -> dict[str, tuple[float | None, int]]:
        metrics: dict[str, tuple[float | None, int]] = {}
        for name in ("decision", "action item"):
            found = [e for e in self.extraction if e.kind == name]
            scores = found[0].scores if found else Scores(0, 0, 0)
            metrics[f"{name} precision"] = (scores.precision, scores.extracted)
            metrics[f"{name} recall"] = (scores.recall, scores.gold)
            metrics[f"{name} F1"] = (scores.f1, scores.gold)
        return metrics


def _share(flags: Sequence[bool]) -> float | None:
    return mean([1.0 if flag else 0.0 for flag in flags])


def _scope_ids(question: GoldQuestion, ids: dict[str, UUID]) -> tuple[UUID, ...]:
    return tuple(ids[key] for key in question.scope)


async def evaluate_retrieval(
    gold: GoldSet,
    ids: dict[str, UUID],
    unit_of_work: Callable[[], SqlUnitOfWork],
    embedder: Embedder,
) -> list[RetrievalResult]:
    keys = {meeting_id: key for key, meeting_id in ids.items()}
    results = []
    for q in (q for q in gold.questions if q.answerable):
        filters = SearchFilters(
            meeting_ids=_scope_ids(q, ids), speakers=(q.speaker,) if q.speaker else ()
        )
        async with unit_of_work() as uow:
            hits = await HybridRetriever(uow.chunks, embedder).search(q.question, filters, K)
        spans = [ChunkSpan(h.meeting_id, h.first_seq, h.last_seq) for h in hits]
        relevant = relevance(spans, [GoldLine(ids[e.meeting], e.seq) for e in q.evidence])
        results.append(
            RetrievalResult(
                id=q.id,
                question=q.question,
                hit=hit_at_k(relevant),
                precision=precision_at_k(relevant),
                reciprocal_rank=reciprocal_rank(relevant),
                gold=[(e.meeting, e.seq) for e in q.evidence],
                retrieved=[
                    RetrievedChunk(keys[s.meeting_id], s.first_seq, s.last_seq, r)
                    for s, r in zip(spans, relevant, strict=True)
                ],
            )
        )
    return results


async def run_chat(
    gold: GoldSet,
    ids: dict[str, UUID],
    unit_of_work: Callable[[], SqlUnitOfWork],
    embedder: Embedder,
    llm: FallbackLLMClient,
    pause_s: float,
) -> list[ChatRun]:
    """Ask every question as a new chat, exactly as the app does."""
    runs = []
    for q in gold.questions:
        runs.append(await _ask(q, _scope_ids(q, ids), unit_of_work, embedder, llm))
        await asyncio.sleep(pause_s)
    return runs


async def _ask(
    q: GoldQuestion,
    scope: tuple[UUID, ...],
    unit_of_work: Callable[[], SqlUnitOfWork],
    embedder: Embedder,
    llm: FallbackLLMClient,
) -> ChatRun:
    async with unit_of_work() as uow:
        chat = ChatService(
            meetings=uow.meetings,
            outcomes=uow.outcomes,
            conversations=uow.conversations,
            retriever=HybridRetriever(uow.chunks, embedder),
            router=QuestionRouter(llm),
            llm=llm,
            unit_of_work=unit_of_work,
        )
        prepared = await chat.prepare(q.question, meeting_ids=scope)
        pieces: list[str] = []
        answered = False
        try:
            async for event in chat.answer(prepared):
                if isinstance(event, Token):
                    pieces.append(event.text)
                elif isinstance(event, Done):
                    answered = event.answered
        except DependencyUnavailableError:
            return ChatRun(q, prepared.routed, prepared.lines, "", False, "no model answered")
    return ChatRun(q, prepared.routed, prepared.lines, "".join(pieces), answered)


async def judge_answers(
    runs: Sequence[ChatRun], judge: Judge, pause_s: float
) -> list[JudgedAnswer]:
    """Grade each answer to an answerable question. A failed grading is recorded, not hidden."""
    judged = []
    for run in runs:
        if not run.question.answerable or run.error is not None:
            continue
        q = run.question
        try:
            verdict = await judge.grade(q.question, q.reference_answer, run.lines, run.answer)
        except (ModelCallError, JudgeError) as error:
            judged.append(JudgedAnswer(run, None, str(error)))
        else:
            judged.append(JudgedAnswer(run, verdict))
        await asyncio.sleep(pause_s)
    return judged


@dataclass(frozen=True, slots=True)
class Options:
    retrieval_only: bool
    chat: bool  # ask the questions (and judge the answers)
    judge: bool
    judge_model: str
    pause_s: float


async def run(settings: Settings, options: Options) -> Report:
    gold = load_gold_set()
    engine = create_engine(eval_database_url(settings.database_url))
    session_factory = create_session_factory(engine)

    def unit_of_work() -> SqlUnitOfWork:
        return SqlUnitOfWork(session_factory)

    embedder = FastEmbedEmbedder(
        settings.embedding_model,
        settings.embedding_dimension,
        settings.embedding_query_prefix,
        settings.embedding_cache_dir,
    )
    report = Report()
    llm = FallbackLLMClient(model_clients(settings, report.models_answered))
    judge_model = _judge_model(settings, options, report.judge_answered)
    try:
        summarizer = NoSummary() if options.retrieval_only else MeetingSummarizer(llm)
        ids = await load_meetings(gold.meetings, unit_of_work, embedder, summarizer, settings)
        print(f"Indexed {len(ids)} sample meetings; running {len(gold.questions)} questions.")
        if not options.retrieval_only:
            report.extraction = await evaluate_extraction(gold, ids, unit_of_work)
        report.retrieval = await evaluate_retrieval(gold, ids, unit_of_work, embedder)
        if options.chat and not options.retrieval_only:
            print("Asking every question through the chat pipeline...")
            report.chat = await run_chat(gold, ids, unit_of_work, embedder, llm, options.pause_s)
            if judge_model is not None:
                print("Grading the answers...")
                report.judged = await judge_answers(
                    report.chat, Judge(judge_model), options.pause_s
                )
    finally:
        await llm.aclose()
        if judge_model is not None:
            await judge_model.aclose()
        await engine.dispose()
    return report


async def evaluate_extraction(
    gold: GoldSet, ids: dict[str, UUID], unit_of_work: Callable[[], SqlUnitOfWork]
) -> list[ExtractionResult]:
    """Compare what the app stored for each sample meeting with the hand labels."""
    stored = {}
    for key, meeting_id in ids.items():
        async with unit_of_work() as uow:
            stored[key] = await uow.outcomes.for_meeting(meeting_id)

    def seqs(sources: Sequence[OutcomeSource]) -> frozenset[int]:
        return frozenset(source.seq for source in sources)

    decisions = compare_outcomes(
        "decision",
        {key: [(d.text, seqs(d.sources)) for d in o.decisions] for key, o in stored.items()},
        [(d.id, d.meeting, frozenset(e.seq for e in d.evidence)) for d in gold.decisions],
    )
    action_items = compare_outcomes(
        "action item",
        {key: [(a.task, seqs(a.sources)) for a in o.action_items] for key, o in stored.items()},
        [(a.id, a.meeting, frozenset(e.seq for e in a.evidence)) for a in gold.action_items],
    )
    return [decisions, action_items]


def compare_outcomes(
    kind: str,
    extracted: dict[str, list[tuple[str, frozenset[int]]]],
    labels: list[tuple[str, str, frozenset[int]]],
) -> ExtractionResult:
    matched, missed, extra = 0, [], []
    for meeting, items in extracted.items():
        meeting_labels = [(gid, lines) for gid, key, lines in labels if key == meeting]
        pairs = match_by_source(
            [lines for _, lines in items], [lines for _, lines in meeting_labels]
        )
        matched += len(pairs)
        matched_items = {ei for ei, _ in pairs}
        matched_labels = {gi for _, gi in pairs}
        missed += [gid for gi, (gid, _) in enumerate(meeting_labels) if gi not in matched_labels]
        extra += [
            f"{meeting}: {text}" for ei, (text, _) in enumerate(items) if ei not in matched_items
        ]
    total = sum(len(items) for items in extracted.values())
    return ExtractionResult(kind, Scores(matched, total, len(labels)), missed, extra)


def _judge_model(
    settings: Settings, options: Options, answered: Counter[str]
) -> RecordingModel | None:
    """Gemini only: a small local model is not a trustworthy judge (ADR 0007)."""
    if options.retrieval_only or not options.chat or not options.judge:
        return None
    if settings.gemini_api_key is None:
        print("No GEMINI_API_KEY: skipping the judge stage.")
        return None
    gemini = GeminiClient(
        settings.gemini_api_key.get_secret_value(), options.judge_model, settings.llm_timeout_s
    )
    return RecordingModel(gemini, answered)


def format_table(report: Report) -> str:
    rows = [("Metric", "Value", "Target", "n")]
    for name, (value, count) in report.metrics().items():
        target = TARGETS[name].minimum
        shown = "not run" if value is None else f"{value:.2f}"
        mark = ""
        if value is not None and target is not None:
            mark = "  ok" if value >= target else "  BELOW TARGET"
        target_text = "track" if target is None else f">= {target:.2f}"
        rows.append((name, shown + mark, target_text, str(count)))
    widths = [max(len(row[i]) for row in rows) for i in range(4)]
    lines = ["  ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)) for row in rows]
    lines.insert(1, "  ".join("-" * w for w in widths))
    return "\n".join(lines)


def format_misses(report: Report) -> str:
    """The questions behind any shortfall, so a low number can be looked into right away."""
    lines = [f"  retrieval miss   {r.id}: {r.question}" for r in report.retrieval if not r.hit]
    for run in report.chat:
        q = run.question
        if run.error is not None:
            lines.append(f"  chat failed      {q.id}: {run.error}")
            continue
        if not (run.route_ok and run.speaker_ok):
            got = f"{run.routed.route}/{run.routed.speaker}" if run.routed else "none"
            lines.append(f"  router           {q.id}: expected {q.route}/{q.speaker}, got {got}")
        if not q.answerable and run.answered:
            lines.append(f"  not refused      {q.id}: {q.question}")
        if q.answerable and not run.answered:
            # Uncited: an answer with no valid citation, which the app shows as not answered.
            kind = "declined" if run.answer.strip() == NOT_COVERED_ANSWER else "uncited"
            lines.append(f"  {kind:<16} {q.id}: {q.question}")
    for e in report.extraction:
        lines += [f"  missed {e.kind:<12} {gid}" for gid in e.missed]
        lines += [f"  extra {e.kind:<13} {text}" for text in e.extra]
    for j in report.judged:
        q = j.run.question
        if j.verdict is None:
            lines.append(f"  judge failed     {q.id}: {j.error}")
            continue
        unsupported = sum(not c.supported_by_context for c in j.verdict.claims)
        if unsupported:
            lines.append(f"  unsupported      {q.id}: {unsupported} claim(s)")
        if j.verdict.correctness < CORRECTNESS_TARGET:
            lines.append(f"  low correctness  {q.id}: {j.verdict.correctness} ({j.verdict.reason})")
    return "\n".join(lines) if lines else "  none"


def save_details(report: Report, settings: Settings, options: Options) -> Path:
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"run-{datetime.now():%Y%m%d-%H%M%S}.json"
    details: dict[str, Any] = {
        "models": {
            "llm": [settings.gemini_model, settings.ollama_model],
            "judge": options.judge_model,
            "judge_prompt": JUDGE_VERSION,
        },
        "embedding_model": settings.embedding_model,
        "k": K,
        "metrics": {name: value for name, (value, _) in report.metrics().items()},
        "models_answered": dict(report.models_answered),
        "judge_answered": dict(report.judge_answered),
        "retrieval": [asdict(r) for r in report.retrieval],
        "chat": [_chat_details(run) for run in report.chat],
        "extraction": [asdict(e) for e in report.extraction],
        "judged": [
            {
                "id": j.run.question.id,
                "verdict": asdict(j.verdict) if j.verdict else None,
                "error": j.error,
            }
            for j in report.judged
        ],
    }
    path.write_text(json.dumps(details, indent=2), encoding="utf-8")
    return path


def _chat_details(run: ChatRun) -> dict[str, Any]:
    q = run.question
    return {
        "id": q.id,
        "question": q.question,
        "expected_route": q.route,
        "expected_speaker": q.speaker,
        "routed": asdict(run.routed) if run.routed else None,
        "answer": run.answer,
        "answered": run.answered,
        "reference_answer": q.reference_answer,
        "context": label_lines(run.lines),
        "error": run.error,
    }


def main(argv: Sequence[str] | None = None) -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(prog="python -m evals.run", description=__doc__)
    parser.add_argument(
        "--retrieval-only", action="store_true", help="only the search metrics (no LLM calls)"
    )
    parser.add_argument("--no-judge", action="store_true", help="skip the answer-quality judge")
    parser.add_argument(
        "--no-chat",
        action="store_true",
        help="skip the questions: search and extraction only (one model call per meeting)",
    )
    parser.add_argument(
        "--judge-model",
        default=settings.gemini_model,
        help="Gemini model for the judge; a different one has its own free-tier quota",
    )
    parser.add_argument(
        "--pause",
        type=float,
        default=0.0,
        metavar="SECONDS",
        help="wait between LLM calls, to stay under a free-tier rate limit",
    )
    args = parser.parse_args(argv)
    options = Options(
        args.retrieval_only, not args.no_chat, not args.no_judge, args.judge_model, args.pause
    )
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    if options.retrieval_only:
        # Summaries are skipped on purpose (environment.NoSummary); indexing errors still show.
        logging.getLogger("app.services.processing").setLevel(logging.ERROR)

    reset_database(eval_database_url(settings.database_url))
    report = asyncio.run(run(settings, options))

    print()
    print(format_table(report))
    print("\nShortfalls:")
    print(format_misses(report))
    if not options.retrieval_only:
        print(
            f"\nApp model calls (extraction, chat) answered by: {_counts(report.models_answered)}"
        )
        print(f"Judge calls answered by: {_counts(report.judge_answered)} (free tier: no cost)")
    print(f"\nDetails: {save_details(report, settings, options)}")
    return 0


def _counts(counter: Counter[str]) -> str:
    return ", ".join(f"{model} {n}" for model, n in counter.items()) or "none"


if __name__ == "__main__":
    sys.exit(main())
