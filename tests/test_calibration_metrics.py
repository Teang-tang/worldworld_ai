"""人工校准指标测试。"""

import pytest

from eval.calibration_metrics import (
    binary_agreement,
    quadratic_weighted_kappa,
    score_agreement,
)


def test_qwk_perfect_and_offset():
    assert quadratic_weighted_kappa([1, 2, 3, 4, 5], [1, 2, 3, 4, 5]) == 1.0
    offset = quadratic_weighted_kappa([1, 2, 3, 4, 5], [2, 3, 4, 5, 5])
    assert offset < 1.0


def test_score_agreement_metrics():
    result = score_agreement([(4, 4), (3, 2), (5, 4)])
    assert result["n"] == 3
    assert result["exact_rate"] == pytest.approx(1 / 3)
    assert result["within1_rate"] == 1.0
    assert result["mae"] == pytest.approx(2 / 3)
    assert result["bias"] == pytest.approx(2 / 3)


def test_binary_agreement_perfect_and_disagreement():
    perfect = binary_agreement([(True, True), (False, False)])
    assert perfect["accuracy"] == 1.0
    assert perfect["kappa"] == 1.0

    mixed = binary_agreement([(True, True), (True, False), (False, False)])
    assert mixed["accuracy"] == pytest.approx(2 / 3)
    assert mixed["tp"] == 1
    assert mixed["fn"] == 1
    assert mixed["tn"] == 1
    assert mixed["kappa"] < 1.0


def test_empty_pairs():
    assert score_agreement([]) == {"n": 0}
    assert binary_agreement([]) == {"n": 0}
