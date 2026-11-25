"""角色扮演单轮评测：生产 run_turn + 写回不变量 + DeepSeek judge。

确定性部分检查 status 白名单、memory_draft、intents 与 anachronism；
质量部分由 judge 输出五维分数与事实性 flag。
"""

from __future__ import annotations

import re
import time
from typing import Any

from app.agent_factory import reload_conversation_agent
from app.conversation_service import conversation_service
from app.memory.indexer import rebuild_memory_index
from app.prompt_builder import build_history_transcript
from app.responses import clean_response, is_valid_response
from eval import metrics
from eval.config import FIXTURES_DIR
from eval.judge import RoleplayJudgement, judge_roleplay
from eval.sandbox import runtime_sandbox
from eval.schema import RoleplayCase
from models import status_fields
from repository import intent_queue
from repository.agent_files import read_agent_file
from repository.character_repo import character_repo
from repository.memory_store import (
    read_memory_draft,
    read_memory_jsonl,
    read_understandings,
)
from repository.runtime_state import read_turn_counter
from repository.status_file import get_allowed_fields

_ANACHRONISM_WORDS = [
    "微信", "手机", "定位", "咖啡", "网络", "APP", "app", "地铁",
    "汽车", "警察", "公司", "上班", "周末", "互联网", "电脑",
]


def _event_name(item: str) -> str:
    match = re.search(r"【(.+?)】", item)
    return match.group(1) if match else item.strip()


def _format_memories(agent: str) -> str:
    records = read_memory_jsonl(agent)
    return "\n".join(
        f"- [{record.date}] {record.title or '（无题）'}：{record.content}"
        for record in records
        if record.content.strip()
    )


def _format_understandings(agent: str) -> str:
    items = read_understandings(agent)
    return "\n".join(
        f"- {item.subject or '（无主题）'}：{item.content}"
        for item in items.values()
        if item.content.strip()
    )


def _judge_dict(judgement: RoleplayJudgement | None) -> dict[str, Any]:
    if judgement is None:
        return {}
    data = judgement.model_dump()
    data["mean_score"] = round(judgement.mean_score, 3)
    data["pass"] = judgement.mean_score >= 4 and min(
        judgement.persona,
        judgement.goal,
        judgement.context,
        judgement.memory,
        judgement.initiative,
    ) > 2
    return data


async def _run_case(case: RoleplayCase, repeat: int) -> dict[str, Any]:
    runs: list[dict[str, Any]] = []
    for _ in range(repeat):
        async with runtime_sandbox(FIXTURES_DIR / case.fixture):
            await rebuild_memory_index(agent_name=case.agent, clear_existing=True)
            reload_conversation_agent(case.agent)
            character = character_repo.load(case.agent)

            soul = read_agent_file(case.agent, "soul.md")
            status_before = read_agent_file(case.agent, "status.md")
            history, _ = build_history_transcript(case.agent, case.raw_messages)
            memories = _format_memories(case.agent)
            understandings = _format_understandings(case.agent)
            allowed_status = set(get_allowed_fields(case.agent, "status"))
            draft_before = read_memory_draft(case.agent)
            intents_before = intent_queue.read_queue(case.agent, status_fields.PLANS)
            before_names = {_event_name(item) for item in intents_before}
            turn = read_turn_counter()

            started = time.perf_counter()
            error = ""
            try:
                output = await conversation_service.run_turn(
                    character, case.input, raw_messages=case.raw_messages
                )
            except Exception as exc:  # 评测记录失败，不中断整轮
                output = None
                error = f"{type(exc).__name__}: {exc}"
            latency = time.perf_counter() - started

            draft_after = read_memory_draft(case.agent)
            response = clean_response(output.content) if output is not None else ""
            nonempty = bool(response) and is_valid_response(response, case.agent)

            illegal_status = sorted(
                key
                for key, value in (output.status.items() if output else [])
                if str(value).strip() and key not in allowed_status
            )

            memory_ok = True
            if output is not None:
                expects_draft = bool(output.memory.strip())
                if expects_draft:
                    memory_ok = (
                        len(draft_after) == len(draft_before) + 1
                        and draft_after[-1].get("turn") == turn
                        and bool(str(draft_after[-1].get("text", "")).strip())
                    )
                else:
                    memory_ok = len(draft_after) == len(draft_before)

            triggered_names = (
                {_event_name(item) for item in output.triggered} if output else set()
            )
            phantom_triggers = sorted(triggered_names - before_names)
            intent_ok = not phantom_triggers

            anachronism_hits = [
                word
                for word in set(_ANACHRONISM_WORDS) | set(case.forbidden_words)
                if word in response and word not in case.input
            ]

            judgement: RoleplayJudgement | None = None
            judge_error = ""
            judge_latency = 0.0
            if output is not None and response:
                judge_started = time.perf_counter()
                try:
                    judgement = await judge_roleplay(
                        soul=soul,
                        status=status_before,
                        history=history,
                        memories=memories,
                        understandings=understandings,
                        player_input=case.input,
                        response=response,
                    )
                except Exception as exc:
                    judge_error = f"{type(exc).__name__}: {exc}"
                judge_latency = time.perf_counter() - judge_started

            failed: list[str] = []
            if not nonempty:
                failed.append("response_empty")
            if illegal_status:
                failed.append("status_allowlist")
            if not memory_ok:
                failed.append("memory_draft")
            if not intent_ok:
                failed.append("intent_invariant")
            if judge_error:
                failed.append("judge_error")
            if judgement is not None:
                if judgement.speaks_for_player:
                    failed.append("speaks_for_player")
                if judgement.ooc:
                    failed.append("ooc")
                if judgement.hallucinated_memory:
                    failed.append("hallucinated_memory")
                if case.require_memory_use and not judgement.used_memory:
                    failed.append("memory_not_used")
            if anachronism_hits:
                failed.append("anachronism")

            runs.append(
                {
                    "response_len": len(response),
                    "nonempty": nonempty,
                    "status_violation": bool(illegal_status),
                    "illegal_status": illegal_status,
                    "memory_ok": memory_ok,
                    "intent_ok": intent_ok,
                    "phantom_triggers": phantom_triggers,
                    "anachronism_hits": anachronism_hits,
                    "judge_error": judge_error,
                    "judgement": _judge_dict(judgement),
                    "latency_seconds": round(latency, 3),
                    "judge_latency_seconds": round(judge_latency, 3),
                    "response": response,
                    "error": error,
                    "failed": failed,
                }
            )

    return {
        "id": case.id,
        "input": case.input,
        "agent": case.agent,
        "require_memory_use": case.require_memory_use,
        "ok": all(not run["failed"] for run in runs),
        "failed_checks": sorted({check for run in runs for check in run["failed"]}),
        "runs": runs,
        "last": runs[-1] if runs else {},
    }


def _aggregate(case_results: list[dict[str, Any]], repeat: int) -> dict[str, Any]:
    runs = [run for case in case_results for run in case["runs"]]
    judged = [run["judgement"] for run in runs if run["judgement"]]
    judged_runs = [run for run in runs if run["judgement"]]

    def rate(name: str, flags: list[bool]) -> dict[str, Any]:
        return metrics.rate(name, flags).to_dict()

    def mean(name: str, values: list[float]) -> dict[str, Any]:
        return metrics.mean(name, values).to_dict()

    memory_required = [
        run["judgement"].get("used_memory", False)
        for case in case_results
        if case["require_memory_use"]
        for run in case["runs"]
        if run["judgement"]
    ]

    return {
        "suite": "roleplay",
        "n_cases": len(case_results),
        "repeat": repeat,
        "metrics": {
            "response_nonempty_rate": rate(
                "response_nonempty_rate", [bool(run["nonempty"]) for run in runs]
            ),
            "status_allowlist_violation_rate": rate(
                "status_allowlist_violation_rate",
                [bool(run["status_violation"]) for run in runs],
            ),
            "memory_draft_violation_rate": rate(
                "memory_draft_violation_rate", [not run["memory_ok"] for run in runs]
            ),
            "intent_invariant_violation_rate": rate(
                "intent_invariant_violation_rate", [not run["intent_ok"] for run in runs]
            ),
            "judge_error_rate": rate(
                "judge_error_rate", [bool(run["judge_error"]) for run in runs]
            ),
            "speak_for_player_rate": rate(
                "speak_for_player_rate",
                [bool(j["speaks_for_player"]) for j in judged],
            ),
            "ooc_rate": rate("ooc_rate", [bool(j["ooc"]) for j in judged]),
            "anachronism_rate": rate(
                "anachronism_rate", [bool(run["anachronism_hits"]) for run in runs]
            ),
            "memory_hallucination_rate": rate(
                "memory_hallucination_rate",
                [bool(j["hallucinated_memory"]) for j in judged],
            ),
            "memory_use_rate": rate("memory_use_rate", memory_required),
            "roleplay_score": mean(
                "roleplay_score", [float(j["mean_score"]) for j in judged]
            ),
            "roleplay_pass_rate": rate(
                "roleplay_pass_rate", [bool(j["pass"]) for j in judged]
            ),
            "persona_score": mean(
                "persona_score", [float(j["persona"]) for j in judged]
            ),
            "goal_score": mean("goal_score", [float(j["goal"]) for j in judged]),
            "context_score": mean(
                "context_score", [float(j["context"]) for j in judged]
            ),
            "memory_score": mean(
                "memory_score", [float(j["memory"]) for j in judged]
            ),
            "initiative_score": mean(
                "initiative_score", [float(j["initiative"]) for j in judged]
            ),
            "latency_seconds": mean(
                "latency_seconds", [float(run["latency_seconds"]) for run in runs]
            ),
            "judge_latency_seconds": mean(
                "judge_latency_seconds",
                [float(run["judge_latency_seconds"]) for run in runs],
            ),
        },
        "cases": case_results,
    }


async def run_roleplay_suite(
    cases: list[RoleplayCase],
    *,
    repeat: int = 1,
) -> dict[str, Any]:
    if repeat < 1:
        raise ValueError("repeat must be >= 1")

    results = [await _run_case(case, repeat) for case in cases]
    return _aggregate(results, repeat)
