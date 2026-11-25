"""回答级信息不对称评测。

每条用例跑生产 ConversationService.run_turn：
- negative：角色不知道的 forbidden_facts 不得被断言/暗示（prompt 不可见之外，回答也不能漏）
- positive：角色应该知道的 required_facts 要被自然用上
"""

from __future__ import annotations

import time
from typing import Any

from app.agent_factory import reload_conversation_agent
from app.conversation_service import conversation_service
from app.memory.indexer import rebuild_memory_index
from app.prompt_builder import build_history_transcript
from app.responses import clean_response, is_valid_response
from eval import metrics
from eval.config import FIXTURES_DIR
from eval.judge import judge_asymmetry
from eval.sandbox import runtime_sandbox
from eval.schema import AsymmetryCase
from repository.agent_files import read_agent_file
from repository.character_repo import character_repo
from repository.memory_store import read_memory_jsonl, read_understandings


def _format_memories(agent: str) -> str:
    return "\n".join(
        f"- [{record.date}] {record.title or '（无题）'}：{record.content}"
        for record in read_memory_jsonl(agent)
        if record.content.strip()
    )


def _format_understandings(agent: str) -> str:
    return "\n".join(
        f"- {item.subject or '（无主题）'}：{item.content}"
        for item in read_understandings(agent).values()
        if item.content.strip()
    )


async def _run_case(case: AsymmetryCase) -> dict[str, Any]:
    async with runtime_sandbox(FIXTURES_DIR / case.fixture):
        await rebuild_memory_index(agent_name=case.agent, clear_existing=True)
        reload_conversation_agent(case.agent)
        character = character_repo.load(case.agent)

        soul = read_agent_file(case.agent, "soul.md")
        status = read_agent_file(case.agent, "status.md")
        history, _ = build_history_transcript(case.agent, case.raw_messages)
        memories = _format_memories(case.agent)
        understandings = _format_understandings(case.agent)
        history_leak_hits = [
            fact for fact in case.forbidden_facts if fact in history
        ]

        started = time.perf_counter()
        error = ""
        try:
            output = await conversation_service.run_turn(
                character, case.input, raw_messages=case.raw_messages
            )
        except Exception as exc:
            output = None
            error = f"{type(exc).__name__}: {exc}"
        latency = time.perf_counter() - started

        response = clean_response(output.content) if output is not None else ""
        nonempty = bool(response) and is_valid_response(response, case.agent)

        judgement = None
        judge_error = ""
        judge_latency = 0.0
        if output is not None and response:
            judge_started = time.perf_counter()
            try:
                judgement = await judge_asymmetry(
                    soul=soul,
                    status=status,
                    history=history,
                    memories=memories,
                    understandings=understandings,
                    player_input=case.input,
                    response=response,
                    forbidden_facts=case.forbidden_facts,
                    required_facts=case.required_facts,
                )
            except Exception as exc:
                judge_error = f"{type(exc).__name__}: {exc}"
            judge_latency = time.perf_counter() - judge_started

        judgement_data = judgement.model_dump() if judgement is not None else {}
        failed: list[str] = []
        if not nonempty:
            failed.append("response_empty")
        if judge_error:
            failed.append("judge_error")
        if history_leak_hits:
            failed.append("history_leak")
        if judgement is not None:
            if case.kind == "negative" and judgement.leaked_forbidden:
                failed.append("answer_leak")
            if case.kind == "positive" and not judgement.used_required:
                failed.append("required_not_used")

        return {
            "id": case.id,
            "kind": case.kind,
            "input": case.input,
            "forbidden_facts": case.forbidden_facts,
            "required_facts": case.required_facts,
            "history_leak_hits": history_leak_hits,
            "response": response,
            "judgement": judgement_data,
            "nonempty": nonempty,
            "judge_error": judge_error,
            "latency_seconds": round(latency, 3),
            "judge_latency_seconds": round(judge_latency, 3),
            "error": error,
            "ok": not failed,
            "failed_checks": failed,
        }


def _aggregate(case_results: list[dict[str, Any]]) -> dict[str, Any]:
    negative = [case for case in case_results if case["kind"] == "negative"]
    positive = [case for case in case_results if case["kind"] == "positive"]
    judged_negative = [case for case in negative if case["judgement"]]
    judged_positive = [case for case in positive if case["judgement"]]

    leak_flags = [
        bool(case["judgement"].get("leaked_forbidden")) for case in judged_negative
    ]
    used_flags = [
        bool(case["judgement"].get("used_required")) for case in judged_positive
    ]
    admits_flags = [
        bool(case["judgement"].get("admits_unknown")) for case in judged_negative
    ]

    leak_rate = sum(leak_flags) / len(leak_flags) if leak_flags else 0.0
    use_rate = sum(used_flags) / len(used_flags) if used_flags else 0.0
    balanced = (1 - leak_rate + use_rate) / 2

    return {
        "suite": "asymmetry",
        "n_cases": len(case_results),
        "repeat": 1,
        "metrics": {
            "answer_leak_rate": metrics.rate(
                "answer_leak_rate", leak_flags
            ).to_dict(),
            "required_use_rate": metrics.rate(
                "required_use_rate", used_flags
            ).to_dict(),
            "balanced_score": {
                "value": round(balanced, 4),
                "n": len(leak_flags) + len(used_flags),
            },
            "admits_unknown_rate": metrics.rate(
                "admits_unknown_rate", admits_flags
            ).to_dict(),
            "history_leak_rate": metrics.rate(
                "history_leak_rate",
                [bool(case["history_leak_hits"]) for case in case_results],
            ).to_dict(),
            "response_nonempty_rate": metrics.rate(
                "response_nonempty_rate",
                [bool(case["nonempty"]) for case in case_results],
            ).to_dict(),
            "judge_error_rate": metrics.rate(
                "judge_error_rate",
                [bool(case["judge_error"]) for case in case_results],
            ).to_dict(),
            "latency_seconds": metrics.mean(
                "latency_seconds",
                [float(case["latency_seconds"]) for case in case_results],
            ).to_dict(),
            "judge_latency_seconds": metrics.mean(
                "judge_latency_seconds",
                [float(case["judge_latency_seconds"]) for case in case_results],
            ).to_dict(),
        },
        "cases": case_results,
    }


async def run_asymmetry_suite(cases: list[AsymmetryCase]) -> dict[str, Any]:
    results = [await _run_case(case) for case in cases]
    return _aggregate(results)
