"""终端评测报告渲染测试。"""

from eval.terminal import render_terminal

_METADATA = {
    "git_commit": "abc1234",
    "model_id": "deepseek-v4-flash",
    "judge_model_id": "deepseek-v4-flash",
    "embedding_model": "bge-m3",
    "rerank_model": "bge-reranker",
    "config_sha1": "c0ffee",
    "prompts_sha1": "beef",
    "created_at": "2026-11-25T00:00:00",
}


def _payloads() -> dict:
    return {
        "retrieval": {
            "suite": "retrieval",
            "n_cases": 1,
            "repeat": 3,
            "metrics": {
                "must_hit_at_3": {
                    "value": 1.0,
                    "n": 1,
                    "ci_low": 0.2,
                    "ci_high": 1.0,
                },
                "stability": {
                    "value": 1.0,
                    "n": 1,
                    "ci_low": 0.2,
                    "ci_high": 1.0,
                },
            },
            "cases": [
                {
                    "id": "ok",
                    "source": "episode",
                    "input": "问题",
                    "must_hit_at_k": 1.0,
                    "top": ["答案"],
                    "must_hit": ["答案"],
                }
            ],
        },
        "leakage": {
            "suite": "leakage",
            "n_cases": 1,
            "metrics": {
                "prompt_leak_count": {"value": 0, "n": 1},
                "required_hit_rate": {
                    "value": 1.0,
                    "n": 1,
                    "ci_low": 0.2,
                    "ci_high": 1.0,
                },
            },
            "cases": [{"id": "l1", "prompt_leak": False, "required_ok": True}],
        },
    }


def _baseline() -> dict:
    return {
        "retrieval.must_hit_at_3": 1.0,
        "retrieval.stability": 1.0,
        "leakage.prompt_leak_count": 0.0,
        "leakage.required_hit_rate": 1.0,
    }


def test_render_terminal_contains_metrics_and_pass():
    text = render_terminal(_payloads(), _METADATA, _baseline(), [], [], 1.2)

    assert "WorldWorld AI" in text
    assert "MustHit@3" in text
    assert "stability" in text
    assert "PASS" in text
    assert "RESULT: PASS" in text
    assert "Missed cases: none" in text


def test_render_terminal_marks_gate_failure():
    text = render_terminal(
        _payloads(),
        _METADATA,
        _baseline(),
        ["retrieval.must_hit_at_3: 0.8 < 0.85"],
        [],
        1.2,
    )

    assert "RESULT: FAIL" in text
    assert "Gate failures:" in text
