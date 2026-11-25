"""评测指标纯函数测试。"""

import pytest

from eval import metrics


def test_must_hit_requires_all_labels_in_top_k():
    ranked = ["a", "b", "c"]
    assert metrics.must_hit_at_k(ranked, ["a", "b"], 3)
    assert not metrics.must_hit_at_k(ranked, ["a", "d"], 3)
    assert not metrics.must_hit_at_k(ranked, ["a", "b", "c"], 2)


def test_mrr_uses_first_relevant_rank():
    assert metrics.mrr_at_k(["a", "b", "c"], ["b"], 3) == pytest.approx(0.5)
    assert metrics.mrr_at_k(["a", "b", "c"], ["c"], 2) == 0.0
    assert metrics.mrr_at_k(["a", "b", "c"], [], 3) == 0.0


def test_ndcg_perfect_and_miss():
    gains = {"a": 2, "b": 1, "c": 0}
    assert metrics.ndcg_at_k(["a", "b", "c"], gains, 3) == pytest.approx(1.0)
    assert metrics.ndcg_at_k(["c", "c", "c"], gains, 3) == 0.0


def test_ndcg_is_between_zero_and_one():
    gains = {"a": 2, "b": 1, "c": 0}
    value = metrics.ndcg_at_k(["c", "a", "b"], gains, 3)
    assert 0.0 < value < 1.0


def test_rank_of_returns_none_outside_k():
    ranked = ["a", "b", "c"]
    assert metrics.rank_of("b", ranked, 3) == 2
    assert metrics.rank_of("c", ranked, 2) is None


def test_jaccard():
    assert metrics.jaccard([], []) == 1.0
    assert metrics.jaccard(["a", "b"], ["b", "c"]) == pytest.approx(1 / 3)
    assert metrics.jaccard(["a"], ["b"]) == 0.0


def test_wilson_ci_bounds():
    low, high = metrics.wilson_ci(0, 10)
    assert 0.0 <= low <= high <= 1.0
    low, high = metrics.wilson_ci(10, 10)
    assert 0.0 <= low <= high <= 1.0
    assert metrics.wilson_ci(0, 0) == (0.0, 0.0)


def test_rate_metric_value_and_ci():
    metric = metrics.rate("hit", [True, True, False])
    assert metric.value == pytest.approx(2 / 3)
    payload = metric.to_dict()
    assert payload["n"] == 3
    assert payload["ci_low"] <= payload["value"] <= payload["ci_high"]


def test_mean_metric_std_and_bootstrap_is_seeded():
    metric = metrics.mean("score", [1.0, 2.0, 3.0])
    assert metric.value == pytest.approx(2.0)
    assert metric.std == pytest.approx((2 / 3) ** 0.5)
    first = metric.to_dict()
    second = metric.to_dict()
    assert first["ci_low"] == second["ci_low"]
    assert first["ci_high"] == second["ci_high"]
