"""成本/延迟聚合测试。"""

import pytest

from eval import telemetry


def _collector() -> telemetry.UsageCollector:
    collector = telemetry.UsageCollector()
    collector.start_suite("narrator")
    collector.record(
        {
            "kind": "llm",
            "usage_agent": "narrator",
            "usage_phase": "agent_run",
            "input_tokens": 1000,
            "output_tokens": 500,
            "total_tokens": 1500,
            "cache_read_tokens": 400,
            "requests": 1,
            "ok": True,
            "latency_seconds": 2.0,
        }
    )
    collector.record(
        {
            "kind": "llm",
            "usage_agent": "narrator",
            "usage_phase": "agent_run",
            "input_tokens": 500,
            "output_tokens": 100,
            "total_tokens": 600,
            "cache_read_tokens": 0,
            "requests": 1,
            "ok": True,
            "latency_seconds": 4.0,
        }
    )
    collector.record(
        {
            "kind": "embedding",
            "texts": 3,
            "text_chars": 120,
            "ok": True,
            "latency_seconds": 0.5,
        }
    )
    collector.record(
        {
            "kind": "rerank",
            "documents": 10,
            "text_chars": 500,
            "ok": True,
            "latency_seconds": 0.7,
        }
    )
    collector.end_suite("narrator")
    return collector


def test_aggregate_counts_tokens_and_latency(monkeypatch):
    monkeypatch.setattr(telemetry, "PRICE_CONFIGURED", False)
    payload = _collector().aggregate()

    assert payload["metrics"]["llm_calls"]["value"] == 2
    assert payload["metrics"]["llm_input_tokens"]["value"] == 1500
    assert payload["metrics"]["llm_output_tokens"]["value"] == 600
    assert payload["metrics"]["llm_total_tokens"]["value"] == 2100
    assert payload["metrics"]["llm_cache_read_tokens"]["value"] == 400
    assert payload["metrics"]["llm_latency_p95"]["value"] == 4.0
    assert payload["metrics"]["embedding_calls"]["value"] == 1
    assert payload["metrics"]["rerank_docs"]["value"] == 10
    assert payload["metrics"]["suite_time.narrator"]["value"] >= 0
    assert "llm_cost" not in payload["metrics"]
    assert payload["breakdown"][0]["agent"] == "narrator"
    assert payload["breakdown"][0]["cache_read_tokens"] == 400


def test_aggregate_computes_cost_with_cache_price(monkeypatch):
    monkeypatch.setattr(telemetry, "PRICE_CONFIGURED", True)
    monkeypatch.setattr(telemetry, "LLM_INPUT_PRICE_PER_1M", 1.0)
    monkeypatch.setattr(telemetry, "LLM_OUTPUT_PRICE_PER_1M", 2.0)
    monkeypatch.setattr(telemetry, "LLM_CACHE_READ_PRICE_PER_1M", 0.1)
    payload = _collector().aggregate()

    # uncached=1100, cache=400, output=600
    expected = 1100 / 1e6 * 1.0 + 400 / 1e6 * 0.1 + 600 / 1e6 * 2.0
    assert payload["metrics"]["llm_cost"]["value"] == pytest.approx(expected)
    assert payload["breakdown"][0]["cost"] == pytest.approx(expected)
