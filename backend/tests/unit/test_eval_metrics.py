from uuid import uuid4

import pytest

from evals.metrics import (
    ChunkSpan,
    GoldLine,
    Scores,
    hit_at_k,
    match_by_source,
    mean,
    precision_at_k,
    reciprocal_rank,
    relevance,
)

MEETING = uuid4()
OTHER = uuid4()


def test_a_chunk_is_relevant_when_it_contains_a_gold_line_of_the_same_meeting() -> None:
    chunks = [
        ChunkSpan(MEETING, 0, 4),
        ChunkSpan(MEETING, 4, 9),  # seq 4 at the edge counts: chunks overlap by one line
        ChunkSpan(OTHER, 0, 9),  # same seqs, different meeting
        ChunkSpan(MEETING, 10, 12),
    ]

    assert relevance(chunks, [GoldLine(MEETING, 4)]) == [True, True, False, False]


def test_retrieval_metrics() -> None:
    relevant = [False, True, False, True, False, True]

    assert hit_at_k(relevant) == 1.0
    assert hit_at_k(relevant, k=1) == 0.0
    assert precision_at_k(relevant) == pytest.approx(2 / 5)
    assert reciprocal_rank(relevant) == pytest.approx(1 / 2)


def test_short_or_empty_results() -> None:
    assert precision_at_k([True, False]) == pytest.approx(1 / 2)  # only 2 chunks came back
    assert precision_at_k([]) == 0.0
    assert hit_at_k([]) == 0.0
    assert reciprocal_rank([False, False]) == 0.0


def test_mean_of_nothing_is_missing_not_zero() -> None:
    assert mean([]) is None
    assert mean([1.0, 0.0]) == pytest.approx(0.5)


def test_extracted_items_match_labels_that_share_a_source_line() -> None:
    extracted = [frozenset({5}), frozenset({1, 2}), frozenset({9})]
    gold = [frozenset({2, 3}), frozenset({5, 6}), frozenset({7})]

    assert sorted(match_by_source(extracted, gold)) == [(0, 1), (1, 0)]


def test_a_duplicate_matches_only_once() -> None:
    extracted = [frozenset({4}), frozenset({4})]

    assert match_by_source(extracted, [frozenset({4})]) == [(0, 0)]


def test_the_closest_pair_wins() -> None:
    # extracted 0 shares one line with gold 0 but two with gold 1
    extracted = [frozenset({1, 2, 3}), frozenset({1})]
    gold = [frozenset({1}), frozenset({2, 3})]

    assert sorted(match_by_source(extracted, gold)) == [(0, 1), (1, 0)]


def test_precision_recall_and_f1() -> None:
    scores = Scores(matched=3, extracted=4, gold=6)

    assert scores.precision == pytest.approx(0.75)
    assert scores.recall == pytest.approx(0.5)
    assert scores.f1 == pytest.approx(0.6)


def test_scores_with_nothing_to_divide_by() -> None:
    assert Scores(0, 0, 3).precision is None
    assert Scores(0, 0, 3).f1 is None
    assert Scores(0, 2, 3).f1 == 0.0
