"""多轮剧本评测：用生产 narrator + character 循环跑完整小剧本。

每轮：narrator.route → 写 raw → 角色 run_turn → 写 raw → state_updater。
最后用 judge 整体评估人设一致、跨轮矛盾、剧情推进、玩家能动性、记忆探针。
"""

from __future__ import annotations

import time
from typing import Any

from app.agent_factory import reload_conversation_agent
from app.conversation_service import conversation_service
from app.memory.indexer import rebuild_memory_index
from app.narrator_service import narrator_service
from app.proactivity import _time_hour
from app.responses import clean_response, is_valid_response
from eval import metrics
from eval.config import FIXTURES_DIR
from eval.judge import judge_multi_turn
from eval.sandbox import runtime_sandbox
from eval.schema import MultiTurnCase
from models.dates import canonical_cn_date, game_day_number
from repository.agent_files import read_agent_file
from repository.character_repo import character_repo
from repository.config import get_agent_names
from repository.message_router import message_router


def _date_state(output: Any) -> tuple[str | None, int | None, int | None]:
    date = canonical_cn_date(output.date) or canonical_cn_date(output.time)
    day = game_day_number(date) if date else None
    hour = _time_hour(output.time)
    return date, day, hour


async def _run_case(case: MultiTurnCase) -> dict[str, Any]:
    async with runtime_sandbox(FIXTURES_DIR / case.fixture):
        await rebuild_memory_index(clear_existing=True)
        for name in get_agent_names(include_narrator=True):
            reload_conversation_agent(name)

        turns: list[dict[str, Any]] = []
        transcript_parts: list[str] = []
        prev_day: int | None = None
        prev_hour: int | None = None
        prev_location: str | None = None
        max_stall = 0
        stall = 0

        for index, user_input in enumerate([*case.inputs, case.probe], start=1):
            started = time.perf_counter()
            error = ""
            try:
                output, is_valid = await narrator_service.route(user_input)
            except Exception as exc:
                output, is_valid = None, False
                error = f"{type(exc).__name__}: {exc}"
            narrator_latency = time.perf_counter() - started

            targets = list(output.targets) if output is not None else []
            date, day, hour = _date_state(output) if output is not None else (None, None, None)
            date_format = bool(
                output is not None
                and (canonical_cn_date(output.date) or canonical_cn_date(output.time))
                and output.time.strip()
            )
            monotonic = prev_day is None or (day is not None and day >= prev_day)
            if (
                monotonic
                and day is not None
                and prev_day is not None
                and day == prev_day
                and hour is not None
                and prev_hour is not None
            ):
                monotonic = hour >= prev_hour

            responses: list[dict[str, Any]] = []
            if output is not None and is_valid and targets:
                await message_router.broadcast_player_message(targets, user_input)
                await message_router.broadcast_narrator_output(targets, output.model_dump())
                for name in targets:
                    try:
                        character = character_repo.load(name)
                        result = await conversation_service.run_turn(character, user_input)
                        response = clean_response(result.content)
                        ok = bool(response) and is_valid_response(response, name)
                        if ok:
                            await message_router.broadcast_agent_response(name, targets, response)
                        responses.append({"agent": name, "response": response, "ok": ok})
                    except Exception as exc:
                        responses.append(
                            {
                                "agent": name,
                                "response": "",
                                "ok": False,
                                "error": f"{type(exc).__name__}: {exc}",
                            }
                        )
                try:
                    await narrator_service.update_state()
                except Exception:
                    # state_updater 失败不应打断剧本；硬指标里已有下一轮 narrator 校验
                    pass

            responses_ok = bool(responses) and all(item["ok"] for item in responses)
            scene = output.scene_description.strip() if output is not None else ""
            turn_ok = bool(
                output is not None
                and is_valid
                and targets
                and date_format
                and monotonic
                and scene
                and responses_ok
            )

            transcript_parts.append(
                "\n".join(
                    [
                        f"[turn {index}] 玩家: {user_input}",
                        f"[turn {index}] 旁白: {output.location}，{output.date} {output.time}。{output.scene_description}"
                        if output is not None
                        else f"[turn {index}] 旁白: （无输出）",
                        *(
                            f"[turn {index}] {item['agent']}: {item['response']}"
                            for item in responses
                        ),
                    ]
                )
            )

            if output is not None:
                if output.location == prev_location:
                    stall += 1
                else:
                    stall = 1
                max_stall = max(max_stall, stall)
                prev_location = output.location
            if day is not None:
                prev_day = day
            if hour is not None:
                prev_hour = hour

            turns.append(
                {
                    "turn": index,
                    "input": user_input,
                    "parsed": output is not None,
                    "route_valid": bool(is_valid),
                    "targets": targets,
                    "date": output.date if output is not None else "",
                    "time": output.time if output is not None else "",
                    "location": output.location if output is not None else "",
                    "scene": scene,
                    "date_format": date_format,
                    "date_monotonic": monotonic,
                    "responses": responses,
                    "responses_ok": responses_ok,
                    "ok": turn_ok,
                    "latency_seconds": round(narrator_latency, 3),
                    "error": error,
                }
            )

        transcript = "\n\n".join(transcript_parts)
        soul = read_agent_file(case.agent, "soul.md")
        final_status = read_agent_file(case.agent, "status.md")
        judgement = None
        judge_error = ""
        judge_started = time.perf_counter()
        try:
            judgement = await judge_multi_turn(
                soul=soul,
                final_status=final_status,
                transcript=transcript,
                probe=case.probe,
                probe_expectation=case.probe_expectation,
            )
        except Exception as exc:
            judge_error = f"{type(exc).__name__}: {exc}"
        judge_latency = time.perf_counter() - judge_started

        judgement_data = judgement.model_dump() if judgement is not None else {}
        failed: list[str] = []
        if not all(turn["ok"] for turn in turns):
            failed.append("hard_turn")
        if not all(turn["date_monotonic"] for turn in turns):
            failed.append("date_monotonic")
        if judge_error:
            failed.append("judge_error")
        if judgement is not None:
            if judgement.contradictions:
                failed.append("contradictions")
            if not judgement.player_agency_respected:
                failed.append("player_agency")
            if not judgement.memory_probe_ok:
                failed.append("memory_probe")
            if not judgement.overall_pass:
                failed.append("judge_overall")

        return {
            "id": case.id,
            "inputs": case.inputs,
            "probe": case.probe,
            "probe_expectation": case.probe_expectation,
            "turns": turns,
            "transcript": transcript,
            "judgement": judgement_data,
            "judge_error": judge_error,
            "judge_latency_seconds": round(judge_latency, 3),
            "max_stall": max_stall,
            "stall_detected": max_stall >= 3,
            "ok": not failed,
            "failed_checks": failed,
        }


def _aggregate(case_results: list[dict[str, Any]]) -> dict[str, Any]:
    turns = [turn for case in case_results for turn in case["turns"]]
    responses = [
        response for turn in turns for response in turn.get("responses", [])
    ]
    judged = [case["judgement"] for case in case_results if case["judgement"]]

    return {
        "suite": "multi_turn",
        "n_cases": len(case_results),
        "repeat": 1,
        "metrics": {
            "scenario_pass_rate": metrics.rate(
                "scenario_pass_rate", [bool(case["ok"]) for case in case_results]
            ).to_dict(),
            "hard_turn_pass_rate": metrics.rate(
                "hard_turn_pass_rate", [bool(turn["ok"]) for turn in turns]
            ).to_dict(),
            "response_nonempty_rate": metrics.rate(
                "response_nonempty_rate",
                [bool(response["ok"]) for response in responses],
            ).to_dict(),
            "date_monotonic_rate": metrics.rate(
                "date_monotonic_rate",
                [bool(turn["date_monotonic"]) for turn in turns],
            ).to_dict(),
            "persona_consistency": metrics.mean(
                "persona_consistency",
                [float(j["persona_consistency"]) for j in judged],
            ).to_dict(),
            "contradiction_rate": metrics.rate(
                "contradiction_rate",
                [bool(j["contradictions"]) for j in judged],
            ).to_dict(),
            "plot_progression": metrics.mean(
                "plot_progression",
                [float(j["plot_progression"]) for j in judged],
            ).to_dict(),
            "player_agency_rate": metrics.rate(
                "player_agency_rate",
                [bool(j["player_agency_respected"]) for j in judged],
            ).to_dict(),
            "memory_probe_rate": metrics.rate(
                "memory_probe_rate",
                [bool(j["memory_probe_ok"]) for j in judged],
            ).to_dict(),
            "stall_rate": metrics.rate(
                "stall_rate",
                [bool(case["stall_detected"]) for case in case_results],
            ).to_dict(),
            "judge_error_rate": metrics.rate(
                "judge_error_rate",
                [bool(case["judge_error"]) for case in case_results],
            ).to_dict(),
            "judge_latency_seconds": metrics.mean(
                "judge_latency_seconds",
                [float(case["judge_latency_seconds"]) for case in case_results],
            ).to_dict(),
            "turns_per_scenario": metrics.mean(
                "turns_per_scenario",
                [float(len(case["turns"])) for case in case_results],
            ).to_dict(),
        },
        "cases": case_results,
    }


async def run_multi_turn_suite(cases: list[MultiTurnCase]) -> dict[str, Any]:
    results = [await _run_case(case) for case in cases]
    return _aggregate(results)
