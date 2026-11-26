"""角色工厂评测：新角色 soul/status 完整性、设定一致性、与现有角色重复度。"""

from __future__ import annotations

import math
import re
import time
from typing import Any

from app.character_factory import create_character
from app.llm_schema import LLMNewCharacterRequest
from eval import metrics
from eval.config import FIXTURES_DIR
from eval.judge import judge_character_factory
from eval.sandbox import runtime_sandbox
from eval.schema import CharacterFactoryCase
from models.character import get_display_name
from repository.agent_files import read_agent_file
from repository.config import get_agent_names
from repository.llm.embedding import embed_sync
from repository.status_file import extract_status_field

_SECTIONS = ("role", "identity", "goal", "past", "habits", "reactions", "voice")


def _section_text(soul: str, name: str) -> str:
    match = re.search(rf"<{name}>(.*?)</{name}>", soul, re.DOTALL)
    return match.group(1).strip() if match else ""


def _cosine(left: list[float], right: list[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)


def _existing_profiles() -> tuple[list[str], str]:
    souls: list[str] = []
    summaries: list[str] = []
    for name in get_agent_names(include_narrator=False):
        soul = read_agent_file(name, "soul.md")
        souls.append(soul)
        display = get_display_name(name, soul)
        identity = _section_text(soul, "identity").replace("\n", " ")
        summaries.append(f"- {name} / {display}：{identity[:80]}")
    return souls, "\n".join(summaries)


def _spec_text(case: CharacterFactoryCase) -> str:
    lines = [f"background_hint: {case.background_hint}"]
    if case.name_hint:
        lines.append(f"name_hint: {case.name_hint}")
    if case.initial_location:
        lines.append(f"initial_location: {case.initial_location}")
    return "\n".join(lines)


async def _run_case(case: CharacterFactoryCase) -> dict[str, Any]:
    async with runtime_sandbox(FIXTURES_DIR / case.fixture):
        existing_souls, existing_summaries = _existing_profiles()
        spec = LLMNewCharacterRequest(
            background_hint=case.background_hint,
            name_hint=case.name_hint,
            initial_location=case.initial_location,
        )
        started = time.perf_counter()
        info = await create_character(spec)
        latency = time.perf_counter() - started

        if info is None:
            return {
                "id": case.id,
                "created": False,
                "soul_sections_ok": False,
                "status_ok": False,
                "location_ok": False,
                "embedding_similarity": None,
                "embedding_duplicate": False,
                "judgement": {},
                "judge_error": "",
                "error": "create_character returned None",
                "latency_seconds": round(latency, 3),
                "ok": False,
                "failed_checks": ["creation"],
            }

        soul = read_agent_file(info.character_id, "soul.md")
        status = read_agent_file(info.character_id, "status.md")
        section_values = {name: _section_text(soul, name) for name in _SECTIONS}
        soul_sections_ok = all(section_values[name] for name in _SECTIONS)
        status_ok = bool(extract_status_field(status, "身份").strip())
        narrator_locations = extract_status_field(
            read_agent_file("narrator", "status.md"), "角色位置"
        )
        location_ok = (
            not case.initial_location
            or (
                info.display_name in narrator_locations
                and case.initial_location in narrator_locations
            )
        )

        similarity = None
        embedding_error = ""
        try:
            vectors = embed_sync([soul, *existing_souls])
            similarity = max(
                _cosine(vectors[0], vector) for vector in vectors[1:]
            ) if len(vectors) > 1 else 0.0
        except Exception as exc:
            embedding_error = f"{type(exc).__name__}: {exc}"
        embedding_duplicate = bool(similarity is not None and similarity >= 0.95)

        judgement = None
        judge_error = ""
        try:
            judgement = await judge_character_factory(
                spec=_spec_text(case),
                world_setting=read_agent_file("narrator", "soul.md"),
                existing_characters=existing_summaries,
                new_soul=soul,
                new_status=status,
            )
        except Exception as exc:
            judge_error = f"{type(exc).__name__}: {exc}"

        judgement_data = judgement.model_dump() if judgement is not None else {}
        failed: list[str] = []
        if not soul_sections_ok:
            failed.append("soul_sections")
        if not status_ok:
            failed.append("status")
        if not location_ok:
            failed.append("location")
        if embedding_duplicate:
            failed.append("embedding_duplicate")
        if embedding_error:
            failed.append("embedding_error")
        if judge_error:
            failed.append("judge_error")
        if judgement is not None:
            if judgement.spec_fit < 3:
                failed.append("spec_fit")
            if judgement.internal_consistency < 3:
                failed.append("internal_consistency")
            if judgement.voice_quality < 3:
                failed.append("voice_quality")
            if judgement.duplicate_of_existing:
                failed.append("judge_duplicate")

        return {
            "id": case.id,
            "created": True,
            "character_id": info.character_id,
            "display_name": info.display_name,
            "identity": info.identity,
            "soul_sections_ok": soul_sections_ok,
            "soul_sections": {
                name: bool(value) for name, value in section_values.items()
            },
            "status_ok": status_ok,
            "location_ok": location_ok,
            "embedding_similarity": (
                round(similarity, 4) if similarity is not None else None
            ),
            "embedding_duplicate": embedding_duplicate,
            "embedding_error": embedding_error,
            "judgement": judgement_data,
            "judge_error": judge_error,
            "error": "",
            "latency_seconds": round(latency, 3),
            "ok": not failed,
            "failed_checks": failed,
        }


def _aggregate(case_results: list[dict[str, Any]]) -> dict[str, Any]:
    created = [case for case in case_results if case["created"]]
    judged = [case["judgement"] for case in created if case["judgement"]]
    with_location = [case for case in created if case["location_ok"] is not None]

    def rate(name: str, flags: list[bool]) -> dict[str, Any]:
        return metrics.rate(name, flags).to_dict()

    def mean(name: str, values: list[float]) -> dict[str, Any]:
        return metrics.mean(name, values).to_dict()

    return {
        "suite": "character_factory",
        "n_cases": len(case_results),
        "repeat": 1,
        "metrics": {
            "creation_rate": rate(
                "creation_rate", [bool(case["created"]) for case in case_results]
            ),
            "soul_sections_rate": rate(
                "soul_sections_rate",
                [bool(case["soul_sections_ok"]) for case in created],
            ),
            "status_rate": rate(
                "status_rate", [bool(case["status_ok"]) for case in created]
            ),
            "location_rate": rate(
                "location_rate", [bool(case["location_ok"]) for case in with_location]
            ),
            "embedding_duplicate_rate": rate(
                "embedding_duplicate_rate",
                [bool(case["embedding_duplicate"]) for case in created],
            ),
            "spec_fit": mean(
                "spec_fit", [float(j["spec_fit"]) for j in judged]
            ),
            "internal_consistency": mean(
                "internal_consistency",
                [float(j["internal_consistency"]) for j in judged],
            ),
            "voice_quality": mean(
                "voice_quality", [float(j["voice_quality"]) for j in judged]
            ),
            "judge_duplicate_rate": rate(
                "judge_duplicate_rate",
                [bool(j["duplicate_of_existing"]) for j in judged],
            ),
            "judge_error_rate": rate(
                "judge_error_rate",
                [bool(case["judge_error"]) for case in created],
            ),
            "overall_pass_rate": rate(
                "overall_pass_rate",
                [bool(case["ok"]) for case in case_results],
            ),
            "latency_seconds": mean(
                "latency_seconds",
                [float(case["latency_seconds"]) for case in case_results],
            ),
        },
        "cases": case_results,
    }


async def run_character_factory_suite(
    cases: list[CharacterFactoryCase],
) -> dict[str, Any]:
    results = [await _run_case(case) for case in cases]
    return _aggregate(results)
