import pytest

from app.retrieval.fusion import RRF_K, reciprocal_rank_fusion


def test_an_item_found_by_both_searches_beats_items_found_by_one() -> None:
    fused = reciprocal_rank_fusion([["a", "b"], ["c", "b"]])

    assert fused[0][0] == "b"


def test_score_is_the_sum_of_reciprocal_ranks() -> None:
    fused = dict(reciprocal_rank_fusion([["a", "b"], ["b"]]))

    assert fused["a"] == pytest.approx(1 / (RRF_K + 1))
    assert fused["b"] == pytest.approx(1 / (RRF_K + 2) + 1 / (RRF_K + 1))


def test_ties_keep_the_order_first_seen() -> None:
    fused = reciprocal_rank_fusion([["a"], ["b"]])

    assert [key for key, _ in fused] == ["a", "b"]


def test_empty_lists_give_nothing() -> None:
    assert reciprocal_rank_fusion([[], []]) == []
