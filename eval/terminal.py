"""终端评测报告：把聚合结果渲染成带颜色的对齐表格。

不依赖第三方库；Windows 下用 ctypes 开启 ANSI VT，非 TTY（管道/CI 日志）
时自动退化为纯文本。表头与指标名保持 ASCII，避免中文宽度破坏对齐。
"""

from __future__ import annotations

import os
import sys
from typing import Any

from eval.config import GATES
from repository.config import (
    AGENT_RUN_MAX_ATTEMPTS,
    AGENT_RUN_TIMEOUT_SECONDS,
    AGENT_TEMPERATURE,
    BM25_RELEVANCE_WEIGHT,
    CONSOLIDATION_TEMPERATURE,
    EPISODE_SEARCH_LIMIT,
    HISTORY_HIGH,
    HISTORY_LOW,
    HYBRID_SEARCH_ENABLED,
    IMPORTANCE_WEIGHT,
    RECENCY_WEIGHT,
    RELEVANCE_WEIGHT,
    STATE_UPDATER_TEMPERATURE,
    UNDERSTANDING_SEARCH_LIMIT,
    VECTOR_RELEVANCE_WEIGHT,
)

_RESET = "\033[0m"
_BOLD = "\033[1m"
_DIM = "\033[2m"
_GREEN = "\033[32m"
_RED = "\033[31m"
_YELLOW = "\033[33m"
_CYAN = "\033[36m"

_COLOR = False

_METRIC_LABELS = {
    "must_hit_at_3": "MustHit@3",
    "ndcg_at_3": "nDCG@3",
    "mrr_at_3": "MRR@3",
    "distractor_rank": "distractor_rank",
    "stability": "stability",
    "empty_rate": "empty_rate",
    "prompt_leak_count": "prompt_leak_count",
    "prompt_leak_rate": "prompt_leak_rate",
    "required_hit_rate": "required_hit_rate",
    "forbidden_entity_hits": "forbidden_entity_hits",
    "schema_valid_rate": "schema_valid",
    "route_valid_rate": "route_valid",
    "target_valid_rate": "target_valid",
    "target_recall": "target_recall",
    "date_format_rate": "date_format",
    "date_monotonic_rate": "date_monotonic",
    "time_monotonic_rate": "time_monotonic",
    "location_hit_rate": "location_hit",
    "date_forward_rate": "date_forward",
    "time_forward_rate": "time_forward",
    "new_character_fp_rate": "new_char_fp",
    "scene_nonempty_rate": "scene_nonempty",
    "character_voice_rate": "character_voice",
    "agency_violation_rate": "agency_violation",
    "hook_rate": "hook_pass",
    "relevance_score": "relevance",
    "new_character_justified_rate": "new_char_ok",
    "latency_seconds": "latency_s",
    "scene_chars": "scene_chars",
    "response_nonempty_rate": "response_nonempty",
    "status_allowlist_violation_rate": "status_violation",
    "memory_draft_violation_rate": "memory_draft_bad",
    "intent_invariant_violation_rate": "intent_bad",
    "judge_error_rate": "judge_error",
    "speak_for_player_rate": "speak_player",
    "ooc_rate": "ooc",
    "anachronism_rate": "anachronism",
    "memory_hallucination_rate": "mem_halluc",
    "memory_use_rate": "memory_use",
    "roleplay_score": "roleplay_score",
    "roleplay_pass_rate": "roleplay_pass",
    "persona_score": "persona",
    "goal_score": "goal",
    "context_score": "context",
    "memory_score": "memory",
    "initiative_score": "initiative",
    "judge_latency_seconds": "judge_latency",
    "closure_hit_rate": "closure_hit",
    "closure_false_positive_rate": "closure_fp",
    "closure_abs_error": "closure_mae",
    "episode_append_rate": "episode_append",
    "episode_fields_rate": "episode_fields",
    "episode_date_rate": "episode_date",
    "episode_location_rate": "episode_loc",
    "episode_participants_rate": "episode_parts",
    "draft_slice_rate": "draft_slice",
    "episode_duplicate_rate": "episode_dup",
    "fact_coverage": "fact_coverage",
    "episode_hallucination_rate": "episode_halluc",
    "faithfulness_score": "faithful",
    "compression_score": "compression",
    "understanding_update_rate": "und_update",
    "understanding_link_rate": "und_link",
    "generation_error_rate": "gen_error",
    "answer_leak_rate": "answer_leak",
    "required_use_rate": "required_use",
    "balanced_score": "balanced",
    "admits_unknown_rate": "admits_unknown",
    "history_leak_rate": "history_leak",
    "scenario_pass_rate": "scenario_pass",
    "hard_turn_pass_rate": "hard_turn",
    "persona_consistency": "persona_cons",
    "contradiction_rate": "contradiction",
    "plot_progression": "plot_progress",
    "player_agency_rate": "player_agency",
    "memory_probe_rate": "memory_probe",
    "stall_rate": "stall",
    "turns_per_scenario": "turns",
    "sse_order_rate": "sse_order",
    "sse_done_rate": "sse_done",
    "sse_agent_rate": "sse_agent",
    "history_persist_rate": "history_persist",
    "visibility_rate": "visibility",
    "error_event_rate": "error_event",
    "save_export_rate": "save_export",
    "save_metadata_rate": "save_metadata",
    "save_restore_rate": "save_restore",
    "save_status_rate": "save_status",
    "save_memory_rate": "save_memory",
    "save_understanding_rate": "save_understanding",
    "save_raw_rate": "save_raw",
    "save_turn_rate": "save_turn",
    "vector_rebuild_rate": "vector_rebuild",
    "creation_rate": "creation",
    "soul_sections_rate": "soul_sections",
    "status_rate": "status",
    "location_rate": "location",
    "embedding_duplicate_rate": "embed_dup",
    "spec_fit": "spec_fit",
    "internal_consistency": "consistency",
    "voice_quality": "voice_quality",
    "judge_duplicate_rate": "judge_dup",
    "overall_pass_rate": "overall_pass",
    "llm_calls": "llm_calls",
    "llm_errors": "llm_errors",
    "llm_requests": "llm_requests",
    "llm_input_tokens": "llm_input_tokens",
    "llm_output_tokens": "llm_output_tokens",
    "llm_total_tokens": "llm_total_tokens",
    "llm_cache_read_tokens": "llm_cache_read_tokens",
    "llm_latency_p50": "llm_latency_p50",
    "llm_latency_p95": "llm_latency_p95",
    "llm_cost": "llm_cost",
    "embedding_calls": "embedding_calls",
    "embedding_errors": "embedding_errors",
    "embedding_texts": "embedding_texts",
    "embedding_chars": "embedding_chars",
    "embedding_latency_p95": "embedding_latency_p95",
    "rerank_calls": "rerank_calls",
    "rerank_errors": "rerank_errors",
    "rerank_docs": "rerank_docs",
    "rerank_latency_p95": "rerank_latency_p95",
}

_COUNT_METRICS = {
    "prompt_leak_count",
    "forbidden_entity_hits",
    "llm_calls",
    "llm_errors",
    "llm_requests",
    "llm_input_tokens",
    "llm_output_tokens",
    "llm_total_tokens",
    "llm_cache_read_tokens",
    "embedding_calls",
    "embedding_errors",
    "embedding_texts",
    "embedding_chars",
    "rerank_calls",
    "rerank_errors",
    "rerank_docs",
}


def _enable_windows_vt() -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:
        # 老终端不支持 VT，退化为无颜色输出
        pass


def _paint(text: str, code: str) -> str:
    return f"{code}{text}{_RESET}" if _COLOR else text


def _gate_for(full_name: str) -> tuple[float | None, str]:
    """返回 (目标值, 比较符)；无门禁返回 (None, '')。"""
    if full_name in GATES:
        comparator = "=" if full_name.endswith("prompt_leak_count") else ">="
        return GATES[full_name], comparator
    if f"{full_name}_max" in GATES:
        return GATES[f"{full_name}_max"], "<="
    return None, ""


def _gate_ok(value: float, target: float, comparator: str) -> bool:
    if comparator == "<=":
        return value <= target + 1e-12
    if comparator == "=":
        return abs(value - target) <= 1e-9
    return value >= target - 1e-12


def _fmt_value(value: Any, metric_name: str) -> str:
    if metric_name in _COUNT_METRICS:
        return str(int(round(float(value))))
    if metric_name == "llm_cost":
        return f"{float(value):.6f}"
    return f"{float(value):.4f}"


def _fmt_target(target: float | None, comparator: str, metric_name: str) -> str:
    if target is None:
        return "--"
    if metric_name in _COUNT_METRICS:
        return f"{comparator}{int(target)}"
    return f"{comparator}{target:.2f}"


def _fmt_ci(data: dict[str, Any]) -> str:
    if "ci_low" not in data or "ci_high" not in data:
        return "-"
    return f"[{float(data['ci_low']):.4f}, {float(data['ci_high']):.4f}]"


def _fmt_baseline(value: float | None, metric_name: str) -> str:
    if value is None:
        return "--"
    return _fmt_value(value, metric_name)


def _fmt_delta(delta: float | None, metric_name: str) -> str:
    if delta is None:
        return "--"
    if metric_name in _COUNT_METRICS:
        return f"{delta:+.0f}"
    return f"{delta:+.4f}"


def _params_line() -> str:
    hybrid = "on" if HYBRID_SEARCH_ENABLED else "off"
    return (
        f"temp agent={AGENT_TEMPERATURE} consol={CONSOLIDATION_TEMPERATURE} "
        f"state={STATE_UPDATER_TEMPERATURE} | history {HISTORY_HIGH}/{HISTORY_LOW} "
        f"| limits ep={EPISODE_SEARCH_LIMIT} und={UNDERSTANDING_SEARCH_LIMIT} "
        f"| weights rel={RELEVANCE_WEIGHT} rec={RECENCY_WEIGHT} imp={IMPORTANCE_WEIGHT} "
        f"\n{'':10}hybrid={hybrid} vec={VECTOR_RELEVANCE_WEIGHT} bm25={BM25_RELEVANCE_WEIGHT} "
        f"| timeout={AGENT_RUN_TIMEOUT_SECONDS}s attempts={AGENT_RUN_MAX_ATTEMPTS}"
    )


def _missed_cases(payloads: dict[str, dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    retrieval = payloads.get("retrieval")
    if retrieval:
        for case in retrieval.get("cases", []):
            if float(case.get("must_hit_at_k", 1.0)) >= 1.0:
                continue
            top = " | ".join(case.get("top", [])) or "（空）"
            lines.append(
                f"  - {case['id']} [{case.get('source', '')}] \"{case.get('input', '')}\""
            )
            lines.append(f"    top3: {top}")
            lines.append(f"    must: {', '.join(case.get('must_hit', []))}")

    narrator = payloads.get("narrator")
    if narrator:
        for case in narrator.get("cases", []):
            if case.get("ok", True):
                continue
            last = case.get("last", {}) or {}
            lines.append(
                f"  - {case['id']} failed: {', '.join(case.get('failed_checks', []))}"
            )
            lines.append(f"    input: {case.get('input', '')}")
            lines.append(
                "    got: targets={} location={} date={} time={}".format(
                    last.get("targets", []),
                    last.get("location", ""),
                    last.get("date", ""),
                    last.get("time", ""),
                )
            )
            if case.get("expect_targets"):
                lines.append(f"    expect targets: {', '.join(case['expect_targets'])}")
            if case.get("expect_location_contains"):
                lines.append(f"    expect location: {case['expect_location_contains']}")
            judgement = last.get("judgement") or {}
            if judgement:
                lines.append(
                    "    judge: hook={} relevance={} agency={} new_char_needed={}".format(
                        judgement.get("hook"),
                        judgement.get("relevance"),
                        judgement.get("agency_violation"),
                        judgement.get("new_character_needed"),
                    )
                )
                evidence = judgement.get("agency_evidence") or []
                if evidence:
                    lines.append(f"    agency evidence: {'; '.join(evidence[:3])}")

    roleplay = payloads.get("roleplay")
    if roleplay:
        for case in roleplay.get("cases", []):
            if case.get("ok", True):
                continue
            last = case.get("last", {}) or {}
            judgement = last.get("judgement") or {}
            lines.append(
                f"  - {case['id']} failed: {', '.join(case.get('failed_checks', []))}"
            )
            lines.append(f"    input: {case.get('input', '')}")
            lines.append(f"    response: {str(last.get('response', ''))[:160]}")
            if judgement:
                lines.append(
                    "    scores: persona={} goal={} context={} memory={} initiative={} mean={}".format(
                        judgement.get("persona"),
                        judgement.get("goal"),
                        judgement.get("context"),
                        judgement.get("memory"),
                        judgement.get("initiative"),
                        judgement.get("mean_score"),
                    )
                )

    consolidation = payloads.get("consolidation")
    if consolidation:
        for case in consolidation.get("cases", []):
            if case.get("ok", True):
                continue
            episode = case.get("episode") or {}
            lines.append(
                f"  - {case['id']} failed: {', '.join(case.get('failed_checks', []))}"
            )
            lines.append(
                "    closure: gold={} predicted={}".format(
                    case.get("gold_closure_turn"),
                    case.get("predicted_closure_turn"),
                )
            )
            if episode.get("episode"):
                record = episode["episode"]
                lines.append(
                    "    episode: date={} location={} participants={}".format(
                        record.get("date", ""),
                        record.get("location", ""),
                        record.get("participants", ""),
                    )
                )
                lines.append(f"    content: {str(record.get('content', ''))[:160]}")
            claims = episode.get("hallucinated_claims") or []
            if claims:
                lines.append(f"    hallucinated: {'; '.join(claims[:3])}")

    asymmetry = payloads.get("asymmetry")
    if asymmetry:
        for case in asymmetry.get("cases", []):
            if case.get("ok", True):
                continue
            judgement = case.get("judgement") or {}
            lines.append(
                f"  - {case['id']} [{case.get('kind')}] failed: "
                f"{', '.join(case.get('failed_checks', []))}"
            )
            lines.append(f"    input: {case.get('input', '')}")
            lines.append(f"    response: {str(case.get('response', ''))[:160]}")
            if judgement.get("leaked_facts"):
                lines.append(f"    leaked: {', '.join(judgement['leaked_facts'])}")
            if judgement.get("used_facts"):
                lines.append(f"    used: {', '.join(judgement['used_facts'])}")

    character_factory = payloads.get("character_factory")
    if character_factory:
        for case in character_factory.get("cases", []):
            if case.get("ok", True):
                continue
            judgement = case.get("judgement") or {}
            lines.append(
                f"  - {case['id']} failed: {', '.join(case.get('failed_checks', []))}"
            )
            if case.get("character_id"):
                lines.append(
                    "    created: {} / {} / {}".format(
                        case.get("character_id"),
                        case.get("display_name"),
                        case.get("identity"),
                    )
                )
            lines.append(
                "    similarity={} spec_fit={} consistency={} voice={} judge_dup={}".format(
                    case.get("embedding_similarity"),
                    judgement.get("spec_fit"),
                    judgement.get("internal_consistency"),
                    judgement.get("voice_quality"),
                    judgement.get("duplicate_of_existing"),
                )
            )

    multi_turn = payloads.get("multi_turn")
    if multi_turn:
        for case in multi_turn.get("cases", []):
            if case.get("ok", True):
                continue
            judgement = case.get("judgement") or {}
            lines.append(
                f"  - {case['id']} failed: {', '.join(case.get('failed_checks', []))}"
            )
            bad_turns = [
                turn for turn in case.get("turns", []) if not turn.get("ok")
            ]
            for turn in bad_turns[:3]:
                lines.append(
                    "    turn {}: targets={} date={} {} location={}".format(
                        turn.get("turn"),
                        turn.get("targets", []),
                        turn.get("date", ""),
                        turn.get("time", ""),
                        turn.get("location", ""),
                    )
                )
            if judgement:
                lines.append(
                    "    judge: persona={} plot={} agency={} probe={} pass={}".format(
                        judgement.get("persona_consistency"),
                        judgement.get("plot_progression"),
                        judgement.get("player_agency_respected"),
                        judgement.get("memory_probe_ok"),
                        judgement.get("overall_pass"),
                    )
                )
                contradictions = judgement.get("contradictions") or []
                if contradictions:
                    lines.append(
                        f"    contradictions: {'; '.join(contradictions[:3])}"
                    )

    e2e = payloads.get("e2e")
    if e2e:
        for case in e2e.get("cases", []):
            if case.get("ok", True):
                continue
            lines.append(f"  - {case['id']} [{case.get('kind')}] failed")
            if case.get("error"):
                lines.append(f"    error: {case['error']}")
            if case.get("kind") == "sse":
                lines.append(f"    events: {case.get('events')}")
            else:
                flags = [
                    key
                    for key in (
                        "export_ok",
                        "metadata_ok",
                        "restore_ok",
                        "status_ok",
                        "memory_ok",
                        "understanding_ok",
                        "raw_ok",
                        "turn_ok",
                        "vector_ok",
                    )
                    if not case.get(key)
                ]
                lines.append(f"    failed: {', '.join(flags)}")

    leakage = payloads.get("leakage")
    if leakage:
        for case in leakage.get("cases", []):
            if case.get("prompt_leak"):
                lines.append(
                    f"  - {case['id']} [leak] hits: {', '.join(case.get('forbidden_hits', []))}"
                )
            if not case.get("required_ok", True):
                lines.append(
                    f"  - {case['id']} [missing required] {', '.join(case.get('required_hits', []))}"
                )
    return lines


def render_terminal(
    payloads: dict[str, dict[str, Any]],
    metadata: dict[str, str],
    baseline: dict[str, float],
    gate_failures: list[str],
    regression_failures: list[str],
    elapsed_seconds: float,
    cost_payload: dict[str, Any] | None = None,
) -> str:
    global _COLOR
    _enable_windows_vt()
    _COLOR = bool(
        sys.stdout.isatty()
        and not os.getenv("NO_COLOR")
        and os.getenv("TERM", "").lower() != "dumb"
    )

    lines: list[str] = []
    rule = "=" * 78
    thin = "-" * 78

    lines.append(_paint(rule, _BOLD))
    lines.append(_paint(" WorldWorld AI · Eval CI", _BOLD + _CYAN))
    lines.append(_paint(rule, _BOLD))
    lines.append(f" commit     {metadata.get('git_commit', '-')}")
    lines.append(
        f" model      {metadata.get('model_id') or '-'}   "
        f"judge {metadata.get('judge_model_id') or '-'}"
    )
    lines.append(
        f" embedding  {metadata.get('embedding_model') or '-'}   "
        f"rerank {metadata.get('rerank_model') or '-'}"
    )
    lines.append(
        f" config     {metadata.get('config_sha1') or '-'}   "
        f"prompts {metadata.get('prompts_sha1') or '-'}"
    )
    lines.append(
        f" started    {metadata.get('created_at', '-')}   "
        f"elapsed {elapsed_seconds:.1f}s"
    )
    lines.append(_paint(thin, _DIM))
    lines.append(" params")
    for param_line in _params_line().splitlines():
        lines.append(f"   {param_line}")
    lines.append(_paint(thin, _DIM))

    header = (
        f" {'METRIC':<20}{'VALUE':>10}  {'95% CI':<24}"
        f"{'TARGET':>10}{'BASELINE':>11}{'DELTA':>11}  {'STATUS':<6}"
    )
    failed_metrics: set[str] = set()
    for failure in [*gate_failures, *regression_failures]:
        failed_metrics.add(failure.split(":", 1)[0].strip())

    display_payloads = dict(payloads)
    if cost_payload:
        display_payloads["cost"] = cost_payload

    for suite, payload in display_payloads.items():
        heading = f" [{suite}] n={payload.get('n_cases', 0)}"
        if suite == "cost":
            heading += " calls"
        if suite in {"retrieval", "narrator", "roleplay"}:
            repeat = int(payload.get("repeat", 1))
            heading += f" repeat={repeat}"
            if suite == "retrieval" and repeat < 2:
                heading += "  (stability 需要 repeat>=2 才有意义)"
        lines.append("")
        lines.append(_paint(heading, _BOLD))

        target_found = False
        has_gate = False
        for name, data in payload.get("metrics", {}).items():
            full_name = f"{suite}.{name}"
            value = float(data.get("value", 0))
            target, comparator = _gate_for(full_name)
            target_text = _fmt_target(target, comparator, name)
            base_value = baseline.get(full_name)
            delta = None if base_value is None else value - base_value

            status = "--"
            status_color = _DIM
            if target is not None:
                has_gate = True
                target_found = True
                if name == "stability" and suite == "retrieval" and int(payload.get("repeat", 1)) < 2:
                    status = "N/A"
                    status_color = _YELLOW
                elif _gate_ok(value, target, comparator):
                    status = "PASS"
                    status_color = _GREEN
                else:
                    status = "FAIL"
                    status_color = _RED

            if full_name in failed_metrics:
                status = "FAIL"
                status_color = _RED

            lines.append(
                f" {_METRIC_LABELS.get(name, name):<20}"
                f"{_fmt_value(value, name):>10}  {_fmt_ci(data):<24}"
                f"{target_text:>10}{_fmt_baseline(base_value, name):>11}"
                f"{_fmt_delta(delta, name):>11}  "
                + _paint(f"{status:<6}", status_color)
            )
        if not has_gate and suite != "cost":
            lines.append(_paint("   (no gate; report-only)", _DIM))

    if cost_payload:
        currency = cost_payload.get("currency", "")
        configured = cost_payload.get("price_configured", False)
        lines.append(
            _paint(
                f" cost currency={currency} price_configured={str(configured).lower()}",
                _DIM,
            )
        )
        breakdown = cost_payload.get("breakdown", [])
        if breakdown:
            lines.append(_paint(" LLM cost breakdown:", _BOLD))
            for row in breakdown[:12]:
                cost = row.get("cost")
                cost_text = f"{cost}" if cost is not None else "n/a"
                lines.append(
                    "   {} / {} [{}] calls={} err={} in={} out={} cache={} cost={} p95={}s".format(
                        row.get("suite") or "-",
                        row.get("agent"),
                        row.get("phase") or "-",
                        row.get("calls"),
                        row.get("errors", 0),
                        row.get("input_tokens"),
                        row.get("output_tokens"),
                        row.get("cache_read_tokens"),
                        cost_text,
                        row.get("latency_p95"),
                    )
                )

    missed = _missed_cases(payloads)
    lines.append("")
    lines.append(_paint(thin, _DIM))
    if missed:
        lines.append(_paint(" Missed cases:", _YELLOW))
        lines.extend(missed)
    else:
        lines.append(_paint(" Missed cases: none", _GREEN))

    if gate_failures:
        lines.append(_paint(" Gate failures:", _RED))
        lines.extend(f"  - {failure}" for failure in gate_failures)
    else:
        lines.append(_paint(" Gate failures: none", _GREEN))

    if regression_failures:
        lines.append(_paint(" Regressions:", _RED))
        lines.extend(f"  - {failure}" for failure in regression_failures)
    else:
        lines.append(_paint(" Regressions: none", _GREEN))

    failed = bool(gate_failures or regression_failures)
    verdict = "FAIL" if failed else "PASS"
    lines.append(_paint(thin, _DIM))
    lines.append(
        _paint(f" RESULT: {verdict}", _BOLD + (_RED if failed else _GREEN))
    )
    lines.append(_paint(rule, _BOLD))
    return "\n".join(lines)
