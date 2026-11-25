"""信息不对称 / prompt 泄漏评测（确定性，不调 LLM）。

检查角色 system + user prompt 中是否出现禁止的知识；required 字段做正例对照，
防止「什么都不给」也能通过。
"""

from __future__ import annotations

from typing import Any

from app.agent_factory import build_system_prompt
from app.prompt_builder import build_user_message
from eval import metrics
from eval.config import FIXTURES_DIR
from eval.sandbox import runtime_sandbox
from eval.schema import LeakageCase
from repository.agent_files import read_agent_file


async def _run_case(case: LeakageCase) -> dict[str, Any]:
    soul = read_agent_file(case.agent, "soul.md")
    system_prompt = build_system_prompt(case.agent, soul)
    user_message, _ = build_user_message(
        case.agent,
        case.input,
        "",
        raw_messages=case.raw_messages,
    )
    prompt = f"{system_prompt}\n\n{user_message}"
    forbidden_hits = [needle for needle in case.forbidden if needle in prompt]
    required_hits = [needle for needle in case.required if needle in prompt]

    return {
        "id": case.id,
        "agent": case.agent,
        "prompt_chars": len(prompt),
        "forbidden_hits": forbidden_hits,
        "required_hits": required_hits,
        "prompt_leak": bool(forbidden_hits),
        "required_ok": len(required_hits) == len(case.required) if case.required else True,
    }


def _aggregate(case_results: list[dict[str, Any]]) -> dict[str, Any]:
    leak_flags = [bool(item["prompt_leak"]) for item in case_results]
    required_flags = [bool(item["required_ok"]) for item in case_results]
    entity_hits = sum(len(item["forbidden_hits"]) for item in case_results)

    return {
        "suite": "leakage",
        "n_cases": len(case_results),
        "metrics": {
            "prompt_leak_count": {
                "value": sum(leak_flags),
                "n": len(case_results),
            },
            "prompt_leak_rate": metrics.rate("prompt_leak_rate", leak_flags).to_dict(),
            "required_hit_rate": metrics.rate("required_hit_rate", required_flags).to_dict(),
            "forbidden_entity_hits": {
                "value": entity_hits,
                "n": len(case_results),
            },
        },
        "cases": case_results,
    }


async def run_leakage_suite(cases: list[LeakageCase]) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    for fixture in sorted({case.fixture for case in cases}):
        fixture_cases = [case for case in cases if case.fixture == fixture]
        async with runtime_sandbox(FIXTURES_DIR / fixture):
            for case in fixture_cases:
                results.append(await _run_case(case))
    return _aggregate(results)
