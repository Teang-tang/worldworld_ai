"""Judge 人工校准指标：QWK / Cohen's kappa / 一致率。"""

from __future__ import annotations

from typing import Any


def quadratic_weighted_kappa(
    human: list[int],
    judge: list[int],
    *,
    min_rating: int = 1,
    max_rating: int = 5,
) -> float:
    if len(human) != len(judge):
        raise ValueError("human / judge length mismatch")
    n = len(human)
    if n == 0:
        return 0.0
    labels = list(range(min_rating, max_rating + 1))
    observed = [[0 for _ in labels] for _ in labels]
    human_hist = {label: 0 for label in labels}
    judge_hist = {label: 0 for label in labels}
    for h, j in zip(human, judge, strict=True):
        if h not in human_hist or j not in judge_hist:
            raise ValueError(f"rating out of range: human={h}, judge={j}")
        observed[labels.index(h)][labels.index(j)] += 1
        human_hist[h] += 1
        judge_hist[j] += 1

    denominator = (max_rating - min_rating) ** 2 or 1
    numerator = 0.0
    expected_total = 0.0
    for i, hi in enumerate(labels):
        for j, jj in enumerate(labels):
            weight = (hi - jj) ** 2 / denominator
            expected = human_hist[hi] * judge_hist[jj] / n
            numerator += weight * observed[i][j]
            expected_total += weight * expected
    if expected_total == 0:
        return 1.0
    return 1 - numerator / expected_total


def score_agreement(pairs: list[tuple[int, int]]) -> dict[str, Any]:
    """pairs: (human, judge)，1-5 分。"""
    if not pairs:
        return {"n": 0}
    human = [h for h, _ in pairs]
    judge = [j for _, j in pairs]
    n = len(pairs)
    differences = [h - j for h, j in pairs]
    return {
        "n": n,
        "exact_rate": sum(1 for diff in differences if diff == 0) / n,
        "within1_rate": sum(1 for diff in differences if abs(diff) <= 1) / n,
        "qwk": quadratic_weighted_kappa(human, judge),
        "mae": sum(abs(diff) for diff in differences) / n,
        "bias": sum(differences) / n,
    }


def binary_agreement(pairs: list[tuple[bool, bool]]) -> dict[str, Any]:
    """pairs: (human, judge)，正类表示问题存在。"""
    if not pairs:
        return {"n": 0}
    n = len(pairs)
    tp = sum(1 for h, j in pairs if h and j)
    fp = sum(1 for h, j in pairs if not h and j)
    tn = sum(1 for h, j in pairs if not h and not j)
    fn = sum(1 for h, j in pairs if h and not j)
    accuracy = (tp + tn) / n
    human_pos = (tp + fn) / n
    judge_pos = (tp + fp) / n
    expected = human_pos * judge_pos + (1 - human_pos) * (1 - judge_pos)
    kappa = 1.0 if expected == 1 else (accuracy - expected) / (1 - expected)
    return {
        "n": n,
        "accuracy": accuracy,
        "kappa": kappa,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "human_positive_rate": human_pos,
        "judge_positive_rate": judge_pos,
    }
