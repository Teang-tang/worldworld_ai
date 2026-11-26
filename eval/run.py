"""评测入口。

用法：
    uv run python -m eval.run --suite retrieval --repeat 1
    uv run python -m eval.run --suite all --strict
    uv run python -m eval.run --suite retrieval --write-baseline

报告写入 eval/reports/<timestamp>/，默认不阻塞 CI；加 --strict 才按门禁返回非零。
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

# dotenv 必须先于 eval.config / 内部模块 import：
# config 在 import 期读取 JUDGE_*，llm/embedding.py 固化 EMBEDDING_*。
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
# --judge 必须在 import eval.config 之前写入环境变量
for _index, _arg in enumerate(sys.argv):
    if _arg == "--judge" and _index + 1 < len(sys.argv):
        os.environ["EVAL_JUDGE_PROFILE"] = sys.argv[_index + 1]
load_dotenv(_PROJECT_ROOT / ".env")

from eval.config import (  # noqa: E402
    BASELINES_DIR,
    CASES_DIR,
    GATES,
    JUDGE_MODEL_ID,
    JUDGE_PROFILE,
    LLM_CACHE_READ_PRICE_PER_1M,
    LLM_INPUT_PRICE_PER_1M,
    LLM_OUTPUT_PRICE_PER_1M,
    PRICE_CONFIGURED,
    PRICE_CURRENCY,
    PROJECT_ROOT,
    REGRESSION_TOLERANCE,
    REGRESSION_TOLERANCE_BY_METRIC,
    REPORTS_DIR,
)
from eval.schema import (  # noqa: E402
    AsymmetryCase,
    CharacterFactoryCase,
    ConsolidationCase,
    E2ECase,
    LeakageCase,
    MultiTurnCase,
    NarratorCase,
    RetrievalCase,
    RoleplayCase,
    load_cases,
)
from eval.suites.asymmetry import run_asymmetry_suite  # noqa: E402
from eval.suites.character_factory import run_character_factory_suite  # noqa: E402
from eval.suites.consolidation import run_consolidation_suite  # noqa: E402
from eval.suites.e2e import run_e2e_suite  # noqa: E402
from eval.suites.leakage import run_leakage_suite  # noqa: E402
from eval.suites.multi_turn import run_multi_turn_suite  # noqa: E402
from eval.suites.narrator import run_narrator_suite  # noqa: E402
from eval.suites.retrieval import run_retrieval_suite  # noqa: E402
from eval.suites.roleplay import run_roleplay_suite  # noqa: E402
from eval.telemetry import UsageCollector  # noqa: E402
from eval.terminal import render_terminal  # noqa: E402
from repository.call_usage import reset_call_recorder, set_call_recorder  # noqa: E402


LOWER_IS_BETTER = {
    "empty_rate",
    "prompt_leak_count",
    "prompt_leak_rate",
    "forbidden_entity_hits",
    "narrator.new_character_fp_rate",
    "narrator.character_voice_rate",
    "roleplay.status_allowlist_violation_rate",
    "roleplay.memory_draft_violation_rate",
    "roleplay.intent_invariant_violation_rate",
    "roleplay.judge_error_rate",
    "roleplay.speak_for_player_rate",
    "roleplay.ooc_rate",
    "roleplay.anachronism_rate",
    "roleplay.memory_hallucination_rate",
    "consolidation.closure_false_positive_rate",
    "consolidation.episode_duplicate_rate",
    "consolidation.episode_hallucination_rate",
    "consolidation.judge_error_rate",
    "consolidation.generation_error_rate",
    "asymmetry.answer_leak_rate",
    "asymmetry.history_leak_rate",
    "multi_turn.contradiction_rate",
    "e2e.error_event_rate",
    "character_factory.embedding_duplicate_rate",
    "character_factory.judge_duplicate_rate",
}
RATE_METRICS = {
    "must_hit_at_3",
    "ndcg_at_3",
    "mrr_at_3",
    "stability",
    "required_hit_rate",
    "prompt_leak_rate",
    "schema_valid_rate",
    "route_valid_rate",
    "target_valid_rate",
    "target_recall",
    "date_format_rate",
    "date_monotonic_rate",
    "time_monotonic_rate",
    "location_hit_rate",
    "date_forward_rate",
    "time_forward_rate",
    "new_character_fp_rate",
    "scene_nonempty_rate",
    "character_voice_rate",
    "response_nonempty_rate",
    "status_allowlist_violation_rate",
    "memory_draft_violation_rate",
    "intent_invariant_violation_rate",
    "judge_error_rate",
    "speak_for_player_rate",
    "ooc_rate",
    "anachronism_rate",
    "memory_hallucination_rate",
    "memory_use_rate",
    "roleplay_pass_rate",
    "closure_hit_rate",
    "closure_false_positive_rate",
    "episode_append_rate",
    "episode_fields_rate",
    "episode_date_rate",
    "episode_location_rate",
    "episode_participants_rate",
    "draft_slice_rate",
    "episode_duplicate_rate",
    "episode_hallucination_rate",
    "understanding_update_rate",
    "understanding_link_rate",
    "judge_error_rate",
    "generation_error_rate",
    "answer_leak_rate",
    "required_use_rate",
    "admits_unknown_rate",
    "history_leak_rate",
    "scenario_pass_rate",
    "hard_turn_pass_rate",
    "contradiction_rate",
    "player_agency_rate",
    "memory_probe_rate",
    "stall_rate",
    "sse_order_rate",
    "sse_done_rate",
    "sse_agent_rate",
    "history_persist_rate",
    "visibility_rate",
    "error_event_rate",
    "save_export_rate",
    "save_metadata_rate",
    "save_restore_rate",
    "save_status_rate",
    "save_memory_rate",
    "save_understanding_rate",
    "save_raw_rate",
    "save_turn_rate",
    "vector_rebuild_rate",
    "scenario_pass_rate",
    "creation_rate",
    "soul_sections_rate",
    "status_rate",
    "location_rate",
    "embedding_duplicate_rate",
    "judge_duplicate_rate",
    "overall_pass_rate",
}


def _sha1(path: Path) -> str:
    if not path.exists():
        return ""
    return hashlib.sha1(path.read_bytes()).hexdigest()[:12]


def _git_commit() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return result.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _run_metadata() -> dict[str, str]:
    prompt_blob = b"".join(
        path.read_bytes() for path in sorted((PROJECT_ROOT / "prompts").glob("*.py"))
    )
    return {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "git_commit": _git_commit(),
        "model_id": os.getenv("LLM_MODEL_ID", ""),
        "judge_model_id": JUDGE_MODEL_ID,
        "judge_profile": JUDGE_PROFILE,
        "embedding_model": os.getenv("EMBEDDING_MODEL_ID") or os.getenv("EMBEDDING_MODEL", ""),
        "rerank_model": os.getenv("RERANK_MODEL", ""),
        "price_configured": str(PRICE_CONFIGURED).lower(),
        "price_currency": PRICE_CURRENCY,
        "price_input_per_1m": str(LLM_INPUT_PRICE_PER_1M),
        "price_output_per_1m": str(LLM_OUTPUT_PRICE_PER_1M),
        "price_cache_read_per_1m": str(LLM_CACHE_READ_PRICE_PER_1M),
        "config_sha1": _sha1(PROJECT_ROOT / "config.toml"),
        "prompts_sha1": hashlib.sha1(prompt_blob).hexdigest()[:12],
    }


def _flatten(suite: str, payload: dict[str, Any]) -> dict[str, float]:
    return {
        f"{suite}.{name}": float(data["value"])
        for name, data in payload.get("metrics", {}).items()
    }


def _gate_failures(payloads: dict[str, dict[str, Any]]) -> list[str]:
    flat: dict[str, float] = {}
    for suite, payload in payloads.items():
        flat.update(_flatten(suite, payload))

    failures: list[str] = []
    for key, target in GATES.items():
        if key.endswith("_max"):
            actual = flat.get(key.removesuffix("_max"))
            if actual is not None and actual > target:
                failures.append(f"{key}: {actual:.3f} > {target:.3f}")
            continue
        if key.endswith("_count"):
            actual = flat.get(key)
            if actual is not None and actual > target:
                failures.append(f"{key}: {actual} > {target}")
            continue
        actual = flat.get(key)
        if actual is None:
            continue
        if actual < target:
            failures.append(f"{key}: {actual:.3f} < {target:.3f}")
    return failures


def _gated_metric_names() -> set[str]:
    """把 GATES 的 `_max` 键还原成实际指标名，用于筛选回归比较对象。"""
    return {
        key.removesuffix("_max") if key.endswith("_max") else key
        for key in GATES
    }


def _regression_failures(
    payloads: dict[str, dict[str, Any]],
    baseline: dict[str, float],
) -> list[str]:
    # 只比较有门禁的指标；延迟/场景长度等 report-only 值天然波动，
    # 不能进 CI 回归判定。
    gated = _gated_metric_names()
    failures: list[str] = []
    for suite, payload in payloads.items():
        for name, current in _flatten(suite, payload).items():
            if name not in baseline or name not in gated:
                continue
            previous = float(baseline[name])
            if name in REGRESSION_TOLERANCE_BY_METRIC:
                tolerance = REGRESSION_TOLERANCE_BY_METRIC[name]
            else:
                tolerance = REGRESSION_TOLERANCE["rate"] if any(
                    token in name for token in RATE_METRICS
                ) else REGRESSION_TOLERANCE["mean_5"]
            if any(name.endswith(token) for token in LOWER_IS_BETTER):
                if current > previous + tolerance:
                    failures.append(f"{name}: {current:.3f} > baseline {previous:.3f} + {tolerance}")
            elif current < previous - tolerance:
                failures.append(f"{name}: {current:.3f} < baseline {previous:.3f} - {tolerance}")
    return failures


def _format_metric(
    name: str,
    data: dict[str, Any],
    target: float | None,
    comparator: str = "≥",
) -> str:
    value = data.get("value", 0)
    n = data.get("n", 0)
    ci_low, ci_high = data.get("ci_low"), data.get("ci_high")
    ci = f" [{ci_low}, {ci_high}]" if ci_low is not None else ""
    target_text = f" | target {comparator} {target}" if target is not None else ""
    return f"| `{name}` | {value}{ci} | {n}{target_text} |"


def _markdown(
    payloads: dict[str, dict[str, Any]],
    metadata: dict[str, str],
    cost_payload: dict[str, Any] | None = None,
) -> str:
    lines = [
        "# WorldWorld AI Eval",
        "",
        f"- commit: `{metadata['git_commit']}`",
        f"- model: `{metadata['model_id']}` · judge: `{metadata['judge_model_id']}`",
        f"- embedding: `{metadata['embedding_model']}` · rerank: `{metadata['rerank_model']}`",
        f"- config: `{metadata['config_sha1']}` · prompts: `{metadata['prompts_sha1']}`",
        f"- created: {metadata['created_at']}",
        "",
    ]
    for suite, payload in payloads.items():
        lines.append(f"## {suite} (n={payload.get('n_cases', 0)})")
        lines.append("")
        lines.append("| metric | value | n |")
        lines.append("|---|---|---|")
        targets: dict[str, tuple[float | None, str]] = {
            "retrieval.must_hit_at_3": (GATES.get("retrieval.must_hit_at_3"), "≥"),
            "retrieval.ndcg_at_3": (GATES.get("retrieval.ndcg_at_3"), "≥"),
            "retrieval.mrr_at_3": (GATES.get("retrieval.mrr_at_3"), "≥"),
            "retrieval.empty_rate": (GATES.get("retrieval.empty_rate_max"), "≤"),
            "leakage.prompt_leak_count": (GATES.get("leakage.prompt_leak_count"), "="),
            "leakage.required_hit_rate": (GATES.get("leakage.required_hit_rate"), "≥"),
        }
        for name, data in payload.get("metrics", {}).items():
            target, comparator = targets.get(f"{suite}.{name}", (None, "≥"))
            lines.append(_format_metric(name, data, target, comparator))
        lines.append("")

    if cost_payload:
        lines.append(f"## cost & latency (n={cost_payload.get('n_cases', 0)})")
        lines.append("")
        lines.append(f"- currency: `{cost_payload.get('currency', '')}`")
        if not cost_payload.get("price_configured"):
            lines.append("- LLM cost: n/a（设置 `EVAL_PRICE_INPUT_PER_1M` / `EVAL_PRICE_OUTPUT_PER_1M` 后计算）")
        lines.append("")
        lines.append("| metric | value | n |")
        lines.append("|---|---|---|")
        for name, data in cost_payload.get("metrics", {}).items():
            lines.append(_format_metric(name, data, None))
        breakdown = cost_payload.get("breakdown", [])
        if breakdown:
            lines.append("")
            lines.append("| suite | agent | phase | calls | errors | input | output | cache | cost | p50 | p95 |")
            lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
            for row in breakdown:
                cost = row.get("cost")
                cost_text = f"{cost}" if cost is not None else "n/a"
                lines.append(
                    f"| `{row.get('suite')}` | `{row.get('agent')}` | `{row.get('phase')}` | "
                    f"{row.get('calls')} | {row.get('errors', 0)} | "
                    f"{row.get('input_tokens')} | {row.get('output_tokens')} | "
                    f"{row.get('cache_read_tokens')} | {cost_text} | "
                    f"{row.get('latency_p50')} | {row.get('latency_p95')} |"
                )
        lines.append("")
    return "\n".join(lines)


def _dump_baseline(payloads: dict[str, dict[str, Any]]) -> None:
    BASELINES_DIR.mkdir(parents=True, exist_ok=True)
    for suite, payload in payloads.items():
        flat = _flatten(suite, payload)
        path = BASELINES_DIR / f"{suite}.json"
        path.write_text(json.dumps(flat, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_baseline(suite: str) -> dict[str, float]:
    path = BASELINES_DIR / f"{suite}.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {str(key): float(value) for key, value in data.items()}
    except (json.JSONDecodeError, TypeError, ValueError):
        return {}


async def _traced(collector: UsageCollector | None, name: str, coro):
    if collector is not None:
        collector.start_suite(name)
    try:
        return await coro
    finally:
        if collector is not None:
            collector.end_suite(name)


async def _run(
    args: argparse.Namespace,
    collector: UsageCollector | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, float]]:
    payloads: dict[str, dict[str, Any]] = {}
    baseline: dict[str, float] = {}

    if args.suite in {"retrieval", "all"}:
        cases = load_cases(CASES_DIR / "retrieval.jsonl", RetrievalCase)
        payloads["retrieval"] = await _traced(
            collector,
            "retrieval",
            run_retrieval_suite(cases, repeat=args.repeat),
        )
        baseline.update(_load_baseline("retrieval"))

    if args.suite in {"narrator", "all"}:
        cases = load_cases(CASES_DIR / "narrator.jsonl", NarratorCase)
        payloads["narrator"] = await _traced(
            collector,
            "narrator",
            run_narrator_suite(cases, repeat=args.narrator_repeat),
        )
        baseline.update(_load_baseline("narrator"))

    if args.suite in {"roleplay", "all"}:
        cases = load_cases(CASES_DIR / "roleplay.jsonl", RoleplayCase)
        payloads["roleplay"] = await _traced(
            collector,
            "roleplay",
            run_roleplay_suite(cases, repeat=args.roleplay_repeat),
        )
        baseline.update(_load_baseline("roleplay"))

    if args.suite in {"consolidation", "all"}:
        cases = load_cases(CASES_DIR / "consolidation.jsonl", ConsolidationCase)
        payloads["consolidation"] = await _traced(
            collector, "consolidation", run_consolidation_suite(cases)
        )
        baseline.update(_load_baseline("consolidation"))

    if args.suite in {"asymmetry", "all"}:
        cases = load_cases(CASES_DIR / "asymmetry.jsonl", AsymmetryCase)
        payloads["asymmetry"] = await _traced(
            collector, "asymmetry", run_asymmetry_suite(cases)
        )
        baseline.update(_load_baseline("asymmetry"))

    if args.suite in {"character_factory", "all"}:
        cases = load_cases(
            CASES_DIR / "character_factory.jsonl", CharacterFactoryCase
        )
        payloads["character_factory"] = await _traced(
            collector, "character_factory", run_character_factory_suite(cases)
        )
        baseline.update(_load_baseline("character_factory"))

    # multi_turn 成本高，默认不随 all 运行；用 --suite multi_turn 或 --include-multi-turn 启用
    if args.suite == "multi_turn" or (
        args.suite == "all" and args.include_multi_turn
    ):
        cases = load_cases(CASES_DIR / "multi_turn.jsonl", MultiTurnCase)
        payloads["multi_turn"] = await _traced(
            collector, "multi_turn", run_multi_turn_suite(cases)
        )
        baseline.update(_load_baseline("multi_turn"))

    if args.suite in {"e2e", "all"}:
        cases = load_cases(CASES_DIR / "e2e.jsonl", E2ECase)
        payloads["e2e"] = await _traced(
            collector, "e2e", run_e2e_suite(cases)
        )
        baseline.update(_load_baseline("e2e"))

    if args.suite in {"leakage", "all"}:
        cases = load_cases(CASES_DIR / "leakage.jsonl", LeakageCase)
        payloads["leakage"] = await _traced(
            collector, "leakage", run_leakage_suite(cases)
        )
        baseline.update(_load_baseline("leakage"))

    return payloads, baseline


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="WorldWorld AI eval runner")
    parser.add_argument(
        "--suite",
        choices=[
            "retrieval",
            "narrator",
            "roleplay",
            "consolidation",
            "asymmetry",
            "character_factory",
            "multi_turn",
            "e2e",
            "leakage",
            "all",
        ],
        default="all",
    )
    parser.add_argument(
        "--repeat", type=int, default=1, help="检索套件重复次数（用于 stability）"
    )
    parser.add_argument(
        "--narrator-repeat", type=int, default=1, help="narrator 套件重复次数"
    )
    parser.add_argument(
        "--roleplay-repeat", type=int, default=1, help="roleplay 套件重复次数"
    )
    parser.add_argument(
        "--include-multi-turn",
        action="store_true",
        help="在 --suite all 中额外运行 multi_turn（默认跳过以节省时间）",
    )
    parser.add_argument(
        "--judge",
        choices=["llm", "siliconflow"],
        default=None,
        help="judge profile：llm=LLM_*（默认，快），siliconflow=SiliconFlow 跨模型 judge",
    )
    parser.add_argument("--report-dir", type=Path, default=None)
    parser.add_argument("--write-baseline", action="store_true", help="把本次结果写成 baseline")
    parser.add_argument("--strict", action="store_true", help="门禁失败时返回非零退出码")
    args = parser.parse_args()

    started_at = time.perf_counter()
    collector = UsageCollector()
    token = set_call_recorder(collector.record)
    try:
        payloads, baseline = asyncio.run(_run(args, collector))
    finally:
        reset_call_recorder(token)
    elapsed = time.perf_counter() - started_at
    metadata = _run_metadata()
    cost_payload = collector.aggregate()

    report_dir = args.report_dir or (
        REPORTS_DIR / datetime.now().strftime("%Y%m%d-%H%M%S")
    )
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "result.json").write_text(
        json.dumps(
            {"run": metadata, "suites": payloads, "cost": cost_payload},
            ensure_ascii=False,
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )
    (report_dir / "summary.md").write_text(
        _markdown(payloads, metadata, cost_payload), encoding="utf-8"
    )

    if args.write_baseline:
        _dump_baseline(payloads)

    gate_failures = _gate_failures(payloads)
    regression_failures = _regression_failures(payloads, baseline) if baseline else []

    print(
        render_terminal(
            payloads,
            metadata,
            baseline,
            gate_failures,
            regression_failures,
            elapsed,
            cost_payload=cost_payload,
        )
    )
    print(f" report: {report_dir}")
    if args.write_baseline:
        print(f" baseline: {BASELINES_DIR}")

    if args.strict and (gate_failures or regression_failures):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
