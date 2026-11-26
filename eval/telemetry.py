"""评测运行期成本/延迟采集与聚合。

LLM token 来自 pydantic-ai RunUsage；embedding/rerank 只记录调用次数、文本量和
延迟（接口不返回 token）。金额仅在配置 EVAL_PRICE_* 后计算，避免伪造价格。
"""

from __future__ import annotations

import math
import time
from typing import Any

from eval.config import (
    LLM_CACHE_READ_PRICE_PER_1M,
    LLM_INPUT_PRICE_PER_1M,
    LLM_OUTPUT_PRICE_PER_1M,
    PRICE_CONFIGURED,
    PRICE_CURRENCY,
)


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(percentile / 100 * len(ordered)))
    return ordered[min(len(ordered) - 1, rank - 1)]


def _cost(
    input_tokens: int,
    output_tokens: int,
    cache_read_tokens: int = 0,
) -> float | None:
    if not PRICE_CONFIGURED:
        return None
    cache_price = (
        LLM_CACHE_READ_PRICE_PER_1M
        if LLM_CACHE_READ_PRICE_PER_1M >= 0
        else LLM_INPUT_PRICE_PER_1M
    )
    cached = min(cache_read_tokens, input_tokens)
    uncached = max(input_tokens - cached, 0)
    return (
        uncached / 1_000_000 * LLM_INPUT_PRICE_PER_1M
        + cached / 1_000_000 * cache_price
        + output_tokens / 1_000_000 * LLM_OUTPUT_PRICE_PER_1M
    )


def _metric(value: float | int, n: int = 1) -> dict[str, Any]:
    return {"value": value, "n": n}


class UsageCollector:
    """收集一次 eval run 里的 LLM / embedding / rerank 调用。"""

    def __init__(self) -> None:
        self.entries: list[dict[str, Any]] = []
        self.suite_times: dict[str, float] = {}
        self._suite = ""
        self._suite_started: float | None = None

    # -- 生命周期 ---------------------------------------------------------

    def start_suite(self, name: str) -> None:
        self._suite = name
        self._suite_started = time.perf_counter()

    def end_suite(self, name: str) -> None:
        if self._suite_started is not None:
            self.suite_times[name] = round(time.perf_counter() - self._suite_started, 4)
        self._suite_started = None

    def record(self, payload: dict[str, Any]) -> None:
        entry = dict(payload)
        entry["suite"] = self._suite
        self.entries.append(entry)

    # -- 聚合 -------------------------------------------------------------

    def aggregate(self) -> dict[str, Any]:
        llm = [entry for entry in self.entries if entry.get("kind") == "llm"]
        embedding = [entry for entry in self.entries if entry.get("kind") == "embedding"]
        rerank = [entry for entry in self.entries if entry.get("kind") == "rerank"]

        input_tokens = sum(int(entry.get("input_tokens", 0) or 0) for entry in llm)
        output_tokens = sum(int(entry.get("output_tokens", 0) or 0) for entry in llm)
        total_tokens = sum(
            int(entry.get("total_tokens", 0) or 0) for entry in llm
        ) or (input_tokens + output_tokens)
        cache_read = sum(int(entry.get("cache_read_tokens", 0) or 0) for entry in llm)
        llm_latencies = [float(entry.get("latency_seconds", 0.0) or 0.0) for entry in llm]
        llm_cost = _cost(input_tokens, output_tokens, cache_read)

        by_agent: dict[tuple[str, str, str], dict[str, Any]] = {}
        for entry in llm:
            suite = str(entry.get("suite") or "")
            agent = str(entry.get("usage_agent") or entry.get("label") or "unknown")
            phase = str(entry.get("usage_phase") or "")
            key = (suite, agent, phase)
            row = by_agent.setdefault(
                key,
                {
                    "suite": suite,
                    "agent": agent,
                    "phase": phase,
                    "calls": 0,
                    "errors": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "cache_read_tokens": 0,
                    "latencies": [],
                },
            )
            row["calls"] += 1
            if not entry.get("ok", True):
                row["errors"] += 1
            row["input_tokens"] += int(entry.get("input_tokens", 0) or 0)
            row["output_tokens"] += int(entry.get("output_tokens", 0) or 0)
            row["cache_read_tokens"] += int(entry.get("cache_read_tokens", 0) or 0)
            row["latencies"].append(float(entry.get("latency_seconds", 0.0) or 0.0))

        breakdown: list[dict[str, Any]] = []
        for row in by_agent.values():
            agent_cost = _cost(
                row["input_tokens"], row["output_tokens"], row["cache_read_tokens"]
            )
            breakdown.append(
                {
                    "suite": row["suite"],
                    "agent": row["agent"],
                    "phase": row["phase"],
                    "calls": row["calls"],
                    "errors": row["errors"],
                    "input_tokens": row["input_tokens"],
                    "output_tokens": row["output_tokens"],
                    "cache_read_tokens": row["cache_read_tokens"],
                    "cost": round(agent_cost, 6) if agent_cost is not None else None,
                    "latency_p50": round(_percentile(row["latencies"], 50), 4),
                    "latency_p95": round(_percentile(row["latencies"], 95), 4),
                }
            )
        breakdown.sort(
            key=lambda row: row["input_tokens"] + row["output_tokens"], reverse=True
        )

        metrics: dict[str, dict[str, Any]] = {
            "llm_calls": _metric(len(llm)),
            "llm_errors": _metric(
                sum(1 for entry in llm if not entry.get("ok", True))
            ),
            "llm_requests": _metric(
                sum(int(entry.get("requests", 0) or 0) for entry in llm)
            ),
            "llm_input_tokens": _metric(input_tokens),
            "llm_output_tokens": _metric(output_tokens),
            "llm_total_tokens": _metric(total_tokens),
            "llm_cache_read_tokens": _metric(cache_read),
            "llm_latency_p50": _metric(round(_percentile(llm_latencies, 50), 4)),
            "llm_latency_p95": _metric(round(_percentile(llm_latencies, 95), 4)),
            "embedding_calls": _metric(len(embedding)),
            "embedding_errors": _metric(
                sum(1 for entry in embedding if not entry.get("ok", True))
            ),
            "embedding_texts": _metric(
                sum(int(entry.get("texts", 0) or 0) for entry in embedding)
            ),
            "embedding_chars": _metric(
                sum(int(entry.get("text_chars", 0) or 0) for entry in embedding)
            ),
            "embedding_latency_p95": _metric(
                round(
                    _percentile(
                        [float(entry.get("latency_seconds", 0.0) or 0.0) for entry in embedding],
                        95,
                    ),
                    4,
                )
            ),
            "rerank_calls": _metric(len(rerank)),
            "rerank_errors": _metric(
                sum(1 for entry in rerank if not entry.get("ok", True))
            ),
            "rerank_docs": _metric(
                sum(int(entry.get("documents", 0) or 0) for entry in rerank)
            ),
            "rerank_latency_p95": _metric(
                round(
                    _percentile(
                        [float(entry.get("latency_seconds", 0.0) or 0.0) for entry in rerank],
                        95,
                    ),
                    4,
                )
            ),
        }
        if llm_cost is not None:
            metrics["llm_cost"] = _metric(round(llm_cost, 6))

        for suite, seconds in self.suite_times.items():
            metrics[f"suite_time.{suite}"] = _metric(round(seconds, 4))

        return {
            "suite": "cost",
            "n_cases": len(self.entries),
            "metrics": metrics,
            "breakdown": breakdown,
            "currency": PRICE_CURRENCY,
            "price_configured": PRICE_CONFIGURED,
        }
