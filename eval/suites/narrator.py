"""Narrator 结构化输出评测。

覆盖：schema 解析、合法路由、target 覆盖、日期/时间单调、地点落点、
新角色误触发、场景非空、角色台词混入。全部用生产 `NarratorService.route`
与生产校验器，不重复实现业务逻辑。
"""

from __future__ import annotations

import re
import time
from typing import Any

from app.agent_factory import reload_conversation_agent
from app.narrator_service import narrator_service
from app.proactivity import _time_hour
from app.prompt_builder import build_characters_block, build_history_transcript
from eval import metrics
from eval.config import FIXTURES_DIR
from eval.judge import judge_narrator
from eval.sandbox import runtime_sandbox
from eval.schema import NarratorCase
from models.character import get_display_name
from models.dates import canonical_cn_date, game_day_number
from repository.agent_files import read_agent_file
from repository.config import get_agent_names
from repository.status_file import extract_status_field


def _character_names() -> list[str]:
    names: list[str] = []
    for agent in get_agent_names(include_narrator=False):
        soul = read_agent_file(agent, "soul.md")
        display = get_display_name(agent, soul)
        names.extend([agent, display])
    return names


def _has_character_voice(scene: str, names: list[str]) -> bool:
    """旁白正文里出现 `角色名：` / `## 角色名` 视为越权发言。"""
    for name in names:
        if not name:
            continue
        if re.search(rf"^{re.escape(name)}\s*[:：]", scene, re.MULTILINE):
            return True
        if re.search(rf"^##\s*{re.escape(name)}", scene, re.MULTILINE):
            return True
    return False


def _current_time_context() -> tuple[str | None, int | None, int | None]:
    status = read_agent_file("narrator", "status.md")
    current_time_text = extract_status_field(status, "当前时间")
    current_date = canonical_cn_date(current_time_text) if current_time_text else None
    current_day = game_day_number(current_date) if current_date else None
    current_hour = _time_hour(current_time_text)
    return current_date, current_day, current_hour


def _evaluate_run(
    case: NarratorCase,
    output: Any,
    is_valid: bool,
    current_day: int | None,
    current_hour: int | None,
    latency_seconds: float,
    names: list[str],
    error: str,
) -> dict[str, Any]:
    if output is None:
        return {
            "parsed": False,
            "route_valid": False,
            "target_valid": False,
            "target_hit": False,
            "date_format_ok": False,
            "date_monotonic": False,
            "time_monotonic": False,
            "date_forward_ok": not case.expect_date_forward,
            "time_forward_ok": not case.expect_time_forward,
            "location_hit": not case.expect_location_contains,
            "new_character_fp": False,
            "scene_nonempty": False,
            "character_voice": False,
            "scene_chars": 0,
            "latency_seconds": round(latency_seconds, 3),
            "date": "",
            "time": "",
            "location": "",
            "targets": [],
            "new_characters": [],
            "present_characters": {},
            "character_locations": {},
            "scene_description": "",
            "error": error or "route returned no output",
        }

    targets = list(output.targets)
    valid_agents = set(get_agent_names(include_narrator=False))
    output_date = canonical_cn_date(output.date) or canonical_cn_date(output.time)
    output_day = game_day_number(output_date) if output_date else None
    output_hour = _time_hour(output.time)

    target_valid = all(t in valid_agents for t in targets) and bool(
        targets or output.new_characters
    )
    target_hit = not case.expect_targets or set(case.expect_targets).issubset(set(targets))
    date_format_ok = bool(output_date and output.time.strip())
    date_monotonic = (
        output_day is not None
        and current_day is not None
        and output_day >= current_day
    )
    time_monotonic = True
    if (
        date_monotonic
        and output_day is not None
        and output_day == current_day
        and current_hour is not None
        and output_hour is not None
    ):
        time_monotonic = output_hour >= current_hour

    date_forward_ok = True
    if case.expect_date_forward:
        date_forward_ok = (
            output_day is not None
            and current_day is not None
            and output_day > current_day
        )

    time_forward_ok = True
    if case.expect_time_forward:
        if output_day is not None and current_day is not None and output_day > current_day:
            time_forward_ok = True
        elif (
            output_day == current_day
            and output_hour is not None
            and current_hour is not None
        ):
            time_forward_ok = output_hour > current_hour
        else:
            time_forward_ok = False

    scene = output.scene_description.strip()
    return {
        "parsed": True,
        "route_valid": bool(is_valid),
        "target_valid": target_valid,
        "target_hit": target_hit,
        "date_format_ok": date_format_ok,
        "date_monotonic": date_monotonic,
        "time_monotonic": time_monotonic,
        "date_forward_ok": date_forward_ok,
        "time_forward_ok": time_forward_ok,
        "location_hit": not case.expect_location_contains
        or case.expect_location_contains in output.location,
        "new_character_fp": bool(case.forbid_new_characters and output.new_characters),
        "scene_nonempty": bool(scene),
        "character_voice": _has_character_voice(scene, names),
        "scene_chars": len(scene),
        "latency_seconds": round(latency_seconds, 3),
        "date": output.date,
        "time": output.time,
        "location": output.location,
        "targets": targets,
        "new_characters": [spec.name_hint for spec in output.new_characters],
        "present_characters": output.present_characters,
        "character_locations": output.character_locations,
        "scene_description": scene,
        "error": error,
    }


async def _run_case(case: NarratorCase, repeat: int) -> dict[str, Any]:
    runs: list[dict[str, Any]] = []
    for _ in range(repeat):
        async with runtime_sandbox(FIXTURES_DIR / case.fixture):
            reload_conversation_agent("narrator")
            _, current_day, current_hour = _current_time_context()
            names = _character_names()
            narrator_soul = read_agent_file("narrator", "soul.md")
            narrator_status = read_agent_file("narrator", "status.md")
            history, _ = build_history_transcript("narrator", case.raw_messages)
            characters = build_characters_block(tag="characters")

            started = time.perf_counter()
            error = ""
            try:
                output, is_valid = await narrator_service.route(
                    case.input, raw_messages=case.raw_messages
                )
            except Exception as exc:  # 评测要记录失败，而不是让整轮中断
                output, is_valid = None, False
                error = f"{type(exc).__name__}: {exc}"
            latency = time.perf_counter() - started

            judgement = None
            judge_error = ""
            judge_latency = 0.0
            if output is not None:
                judge_started = time.perf_counter()
                try:
                    judgement = await judge_narrator(
                        soul=narrator_soul,
                        status=narrator_status,
                        history=history,
                        characters=characters,
                        player_input=case.input,
                        narrator_output=output.model_dump_json(indent=2),
                    )
                except Exception as exc:
                    judge_error = f"{type(exc).__name__}: {exc}"
                judge_latency = time.perf_counter() - judge_started

            run = _evaluate_run(
                case,
                output,
                is_valid,
                current_day,
                current_hour,
                latency,
                names,
                error,
            )
            run["judgement"] = judgement.model_dump() if judgement is not None else {}
            run["judge_error"] = judge_error
            run["judge_latency_seconds"] = round(judge_latency, 3)
            runs.append(run)

    failed = sorted(
        key
        for key in (
            "parsed",
            "route_valid",
            "target_valid",
            "target_hit",
            "date_format_ok",
            "date_monotonic",
            "time_monotonic",
            "date_forward_ok",
            "time_forward_ok",
            "location_hit",
            "scene_nonempty",
        )
        if not all(run[key] for run in runs)
    )
    if any(run["new_character_fp"] for run in runs):
        failed.append("new_character_fp")
    if any(run["character_voice"] for run in runs):
        failed.append("character_voice")
    if any(
        run.get("judgement", {}).get("agency_violation")
        for run in runs
    ):
        failed.append("narrator_agency")
    if any(run.get("judge_error") for run in runs):
        failed.append("judge_error")

    return {
        "id": case.id,
        "input": case.input,
        "expect_targets": case.expect_targets,
        "expect_location_contains": case.expect_location_contains,
        "forbid_new_characters": case.forbid_new_characters,
        "expect_date_forward": case.expect_date_forward,
        "expect_time_forward": case.expect_time_forward,
        "ok": not failed,
        "failed_checks": failed,
        "runs": runs,
        "last": runs[-1] if runs else {},
    }


def _aggregate(case_results: list[dict[str, Any]], repeat: int) -> dict[str, Any]:
    runs = [run for case in case_results for run in case["runs"]]

    # 子集指标需要按用例条件筛，不能只看 run；单独构造。
    target_flags = [
        all(run["target_hit"] for run in case["runs"])
        for case in case_results
        if case["expect_targets"]
    ]
    location_flags = [
        all(run["location_hit"] for run in case["runs"])
        for case in case_results
        if case["expect_location_contains"]
    ]
    date_forward_flags = [
        all(run["date_forward_ok"] for run in case["runs"])
        for case in case_results
        if case["expect_date_forward"]
    ]
    time_forward_flags = [
        all(run["time_forward_ok"] for run in case["runs"])
        for case in case_results
        if case["expect_time_forward"]
    ]
    new_char_flags = [
        any(run["new_character_fp"] for run in case["runs"])
        for case in case_results
        if case["forbid_new_characters"]
    ]
    judged = [run["judgement"] for run in runs if run.get("judgement")]
    new_character_judged = [
        judgement for judgement in judged if judgement.get("new_character_needed") is not None
    ]

    return {
        "suite": "narrator",
        "n_cases": len(case_results),
        "repeat": repeat,
        "metrics": {
            "schema_valid_rate": metrics.rate(
                "schema_valid_rate", [bool(run["parsed"]) for run in runs]
            ).to_dict(),
            "route_valid_rate": metrics.rate(
                "route_valid_rate", [bool(run["route_valid"]) for run in runs]
            ).to_dict(),
            "target_valid_rate": metrics.rate(
                "target_valid_rate", [bool(run["target_valid"]) for run in runs]
            ).to_dict(),
            "target_recall": metrics.rate("target_recall", target_flags).to_dict(),
            "date_format_rate": metrics.rate(
                "date_format_rate", [bool(run["date_format_ok"]) for run in runs]
            ).to_dict(),
            "date_monotonic_rate": metrics.rate(
                "date_monotonic_rate", [bool(run["date_monotonic"]) for run in runs]
            ).to_dict(),
            "time_monotonic_rate": metrics.rate(
                "time_monotonic_rate", [bool(run["time_monotonic"]) for run in runs]
            ).to_dict(),
            "location_hit_rate": metrics.rate("location_hit_rate", location_flags).to_dict(),
            "date_forward_rate": metrics.rate("date_forward_rate", date_forward_flags).to_dict(),
            "time_forward_rate": metrics.rate("time_forward_rate", time_forward_flags).to_dict(),
            "new_character_fp_rate": metrics.rate(
                "new_character_fp_rate", new_char_flags
            ).to_dict(),
            "scene_nonempty_rate": metrics.rate(
                "scene_nonempty_rate", [bool(run["scene_nonempty"]) for run in runs]
            ).to_dict(),
            "character_voice_rate": metrics.rate(
                "character_voice_rate", [bool(run["character_voice"]) for run in runs]
            ).to_dict(),
            "agency_violation_rate": metrics.rate(
                "agency_violation_rate",
                [bool(j["agency_violation"]) for j in judged],
            ).to_dict(),
            "hook_rate": metrics.rate(
                "hook_rate", [int(j["hook"]) >= 4 for j in judged]
            ).to_dict(),
            "relevance_score": metrics.mean(
                "relevance_score", [float(j["relevance"]) for j in judged]
            ).to_dict(),
            "new_character_justified_rate": metrics.rate(
                "new_character_justified_rate",
                [bool(j["new_character_needed"]) for j in new_character_judged],
            ).to_dict(),
            "judge_error_rate": metrics.rate(
                "judge_error_rate",
                [bool(run["judge_error"]) for run in runs],
            ).to_dict(),
            "judge_latency_seconds": metrics.mean(
                "judge_latency_seconds",
                [float(run["judge_latency_seconds"]) for run in runs],
            ).to_dict(),
            "latency_seconds": metrics.mean(
                "latency_seconds", [float(run["latency_seconds"]) for run in runs]
            ).to_dict(),
            "scene_chars": metrics.mean(
                "scene_chars", [float(run["scene_chars"]) for run in runs]
            ).to_dict(),
        },
        "cases": case_results,
    }


async def run_narrator_suite(
    cases: list[NarratorCase],
    *,
    repeat: int = 1,
) -> dict[str, Any]:
    if repeat < 1:
        raise ValueError("repeat must be >= 1")

    results = [await _run_case(case, repeat) for case in cases]
    return _aggregate(results, repeat)
