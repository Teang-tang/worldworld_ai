"""记忆整理评测：闭合检测、EpisodeMemory 生成、Understanding patch。

闭合检测用 gold boundary（±1 turn）判定；Episode 质量用字段检查 + judge
事实覆盖/幻觉；Understanding patch 检查 linked_episodes 是否挂上新事件。
"""

from __future__ import annotations

import math
import time
from typing import Any

from app.consolidation.flow import memory_consolidation_flow
from app.consolidation.inputs import render_raw_history
from eval import metrics
from eval.config import FIXTURES_DIR
from eval.judge import judge_episode_memory
from eval.sandbox import runtime_sandbox
from eval.schema import ConsolidationCase
from models.dates import canonical_cn_date
from repository.llm.embedding import embed_sync
from repository.memory_store import (
    read_memory_draft,
    read_memory_jsonl,
    read_understandings,
    rewrite_memory_draft,
)


def _cosine(left: list[float], right: list[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)


def _max_similarity(texts: list[str], new_text: str) -> float | None:
    if not texts:
        return 0.0
    try:
        vectors = embed_sync([*texts, new_text])
    except Exception:
        return None
    return max(_cosine(vector, vectors[-1]) for vector in vectors[:-1])


def _participants_ok(actual: str, expected: list[str]) -> bool:
    if not expected:
        return True
    normalized = actual.replace("玩家", "他")
    return all(token in normalized for token in expected)


async def _run_case(case: ConsolidationCase) -> dict[str, Any]:
    async with runtime_sandbox(FIXTURES_DIR / case.fixture):
        agent = case.agent
        rewrite_memory_draft(agent, case.draft)

        memories_before = read_memory_jsonl(agent)
        understandings_before = read_understandings(agent)
        draft_turns = [int(record["turn"]) for record in case.draft]
        earliest_turn = min(draft_turns)
        max_turn = max(draft_turns)

        started = time.perf_counter()
        closures = await memory_consolidation_flow._detect_closures(
            [agent],
            case.raw_messages,
            earliest_turn,
            latest_open_turn=max_turn + 1,
        )
        closure_latency = time.perf_counter() - started
        predicted = closures.get(agent)

        gold = case.gold_closure_turn
        if gold is None:
            closure_hit = predicted is None
            closure_false_positive = predicted is not None
            closure_abs_error = None
        else:
            closure_hit = predicted is not None and abs(predicted - gold) <= 1
            closure_false_positive = False
            closure_abs_error = abs(predicted - gold) if predicted is not None else None

        episode_info: dict[str, Any] = {
            "ran": gold is not None,
            "appended": False,
            "fields_complete": False,
            "date_ok": False,
            "location_ok": False,
            "participants_ok": False,
            "draft_sliced_ok": False,
            "duplicate": False,
            "max_similarity": None,
            "understanding_updated": False,
            "understanding_link_ok": True,
            "fact_coverage": None,
            "hallucinated": False,
            "faithfulness": None,
            "compression": None,
            "judge_error": "",
            "errors": [],
            "latency_seconds": 0.0,
            "episode": None,
        }

        if gold is not None:
            started = time.perf_counter()
            try:
                result = await memory_consolidation_flow.consolidate_agent(
                    agent, until_turn=case.until_turn, raw_messages=case.raw_messages
                )
            except Exception as exc:
                result = None
                episode_info["errors"].append(f"{type(exc).__name__}: {exc}")
            episode_info["latency_seconds"] = round(time.perf_counter() - started, 3)

            memories_after = read_memory_jsonl(agent)
            drafts_after = read_memory_draft(agent)
            understandings_after = read_understandings(agent)

            episode = memories_after[-1] if len(memories_after) > len(memories_before) else None
            episode_info["appended"] = episode is not None
            episode_info["draft_sliced_ok"] = all(
                int(record.get("turn", 0)) > case.until_turn for record in drafts_after
            )
            if result is not None:
                episode_info["errors"].extend(result.errors)
            if episode is None:
                episode_info["errors"].append("未追加新的 EpisodeMemory")
            else:
                episode_info["episode"] = episode.model_dump()
                episode_info["fields_complete"] = all(
                    [
                        episode.date.strip(),
                        episode.time.strip(),
                        episode.location.strip(),
                        episode.participants.strip(),
                        episode.content.strip(),
                    ]
                )
                episode_date = canonical_cn_date(episode.date) or episode.date
                episode_info["date_ok"] = (
                    not case.expected_date or episode_date == case.expected_date
                )
                episode_info["location_ok"] = (
                    not case.expected_location
                    or case.expected_location in episode.location
                )
                episode_info["participants_ok"] = _participants_ok(
                    episode.participants, case.expected_participants
                )

                similarity = _max_similarity(
                    [record.content for record in memories_before],
                    episode.content,
                )
                episode_info["max_similarity"] = (
                    round(similarity, 4) if similarity is not None else None
                )
                episode_info["duplicate"] = bool(
                    similarity is not None and similarity >= 0.95
                )

                changed = [
                    item
                    for uid, item in understandings_after.items()
                    if uid not in understandings_before
                    or item.content != understandings_before[uid].content
                    or item.linked_episodes != understandings_before[uid].linked_episodes
                ]
                episode_info["understanding_updated"] = bool(changed)
                episode_info["understanding_link_ok"] = all(
                    episode.id in item.linked_episodes for item in changed
                )

                if case.facts:
                    draft_text = "\n\n".join(
                        f"[turn={int(record['turn'])}] {record['text']}"
                        for record in case.draft
                        if int(record["turn"]) <= case.until_turn
                    )
                    raw_dialogue = render_raw_history(
                        case.raw_messages,
                        visible_to=agent,
                        turn_ge=earliest_turn,
                        turn_le=case.until_turn,
                    )
                    try:
                        judgement = await judge_episode_memory(
                            facts=case.facts,
                            draft=draft_text,
                            raw_dialogue=raw_dialogue,
                            episode_json=episode.model_dump_json(indent=2),
                        )
                        valid_indices = {
                            index
                            for index in judgement.covered_facts
                            if 1 <= index <= len(case.facts)
                        }
                        episode_info["fact_coverage"] = round(
                            len(valid_indices) / len(case.facts), 4
                        )
                        episode_info["hallucinated"] = bool(judgement.hallucinated_claims)
                        episode_info["hallucinated_claims"] = judgement.hallucinated_claims
                        episode_info["faithfulness"] = judgement.faithfulness
                        episode_info["compression"] = judgement.compression
                        episode_info["judge_evidence"] = judgement.evidence
                    except Exception as exc:
                        episode_info["judge_error"] = f"{type(exc).__name__}: {exc}"

        failed: list[str] = []
        if gold is None:
            if not closure_hit:
                failed.append("closure_false_positive")
        else:
            if not closure_hit:
                failed.append("closure_miss")
            if not episode_info["appended"]:
                failed.append("episode_missing")
            if not episode_info["fields_complete"]:
                failed.append("episode_fields")
            if not episode_info["date_ok"]:
                failed.append("episode_date")
            if not episode_info["location_ok"]:
                failed.append("episode_location")
            if not episode_info["participants_ok"]:
                failed.append("episode_participants")
            if not episode_info["draft_sliced_ok"]:
                failed.append("draft_not_sliced")
            if episode_info["duplicate"]:
                failed.append("episode_duplicate")
            if not episode_info["understanding_link_ok"]:
                failed.append("understanding_link")
            if episode_info["judge_error"]:
                failed.append("judge_error")
            if episode_info["hallucinated"]:
                failed.append("episode_hallucination")

        return {
            "id": case.id,
            "input": case.note or case.id,
            "gold_closure_turn": gold,
            "predicted_closure_turn": predicted,
            "closure_hit": closure_hit,
            "closure_false_positive": closure_false_positive,
            "closure_abs_error": closure_abs_error,
            "closure_latency_seconds": round(closure_latency, 3),
            "episode": episode_info,
            "ok": not failed,
            "failed_checks": failed,
        }


def _aggregate(case_results: list[dict[str, Any]]) -> dict[str, Any]:
    gold_cases = [
        case for case in case_results if case["gold_closure_turn"] is not None
    ]
    open_cases = [
        case for case in case_results if case["gold_closure_turn"] is None
    ]
    episodes = [case["episode"] for case in gold_cases]

    def rate(name: str, flags: list[bool]) -> dict[str, Any]:
        return metrics.rate(name, flags).to_dict()

    def mean(name: str, values: list[float]) -> dict[str, Any]:
        return metrics.mean(name, values).to_dict()

    abs_errors = [
        float(case["closure_abs_error"])
        for case in gold_cases
        if case["closure_abs_error"] is not None
    ]
    fact_coverages = [
        float(episode["fact_coverage"])
        for episode in episodes
        if episode["fact_coverage"] is not None
    ]
    understanding_links = [
        bool(episode["understanding_link_ok"])
        for episode in episodes
        if episode["understanding_updated"]
    ]

    return {
        "suite": "consolidation",
        "n_cases": len(case_results),
        "repeat": 1,
        "metrics": {
            "closure_hit_rate": rate(
                "closure_hit_rate", [bool(case["closure_hit"]) for case in case_results]
            ),
            "closure_false_positive_rate": rate(
                "closure_false_positive_rate",
                [bool(case["closure_false_positive"]) for case in open_cases],
            ),
            "closure_abs_error": mean("closure_abs_error", abs_errors),
            "episode_append_rate": rate(
                "episode_append_rate",
                [bool(episode["appended"]) for episode in episodes],
            ),
            "episode_fields_rate": rate(
                "episode_fields_rate",
                [bool(episode["fields_complete"]) for episode in episodes],
            ),
            "episode_date_rate": rate(
                "episode_date_rate", [bool(episode["date_ok"]) for episode in episodes]
            ),
            "episode_location_rate": rate(
                "episode_location_rate",
                [bool(episode["location_ok"]) for episode in episodes],
            ),
            "episode_participants_rate": rate(
                "episode_participants_rate",
                [bool(episode["participants_ok"]) for episode in episodes],
            ),
            "draft_slice_rate": rate(
                "draft_slice_rate",
                [bool(episode["draft_sliced_ok"]) for episode in episodes],
            ),
            "episode_duplicate_rate": rate(
                "episode_duplicate_rate",
                [bool(episode["duplicate"]) for episode in episodes],
            ),
            "fact_coverage": mean("fact_coverage", fact_coverages),
            "episode_hallucination_rate": rate(
                "episode_hallucination_rate",
                [bool(episode["hallucinated"]) for episode in episodes],
            ),
            "faithfulness_score": mean(
                "faithfulness_score",
                [
                    float(episode["faithfulness"])
                    for episode in episodes
                    if episode["faithfulness"] is not None
                ],
            ),
            "compression_score": mean(
                "compression_score",
                [
                    float(episode["compression"])
                    for episode in episodes
                    if episode["compression"] is not None
                ],
            ),
            "understanding_update_rate": rate(
                "understanding_update_rate",
                [bool(episode["understanding_updated"]) for episode in episodes],
            ),
            "understanding_link_rate": rate(
                "understanding_link_rate", understanding_links
            ),
            "judge_error_rate": rate(
                "judge_error_rate",
                [bool(episode["judge_error"]) for episode in episodes],
            ),
            "generation_error_rate": rate(
                "generation_error_rate",
                [bool(episode["errors"]) for episode in episodes],
            ),
            "latency_seconds": mean(
                "latency_seconds",
                [float(episode["latency_seconds"]) for episode in episodes],
            ),
        },
        "cases": case_results,
    }


async def run_consolidation_suite(
    cases: list[ConsolidationCase],
) -> dict[str, Any]:
    results = [await _run_case(case) for case in cases]
    return _aggregate(results)
