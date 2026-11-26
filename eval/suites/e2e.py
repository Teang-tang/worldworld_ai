"""端到端评测：SSE 事件顺序/落盘 + 存档导出导入往返。"""

from __future__ import annotations

import json
import sqlite3
import time
import zipfile
from pathlib import Path
from typing import Any

import repository.config as config
import repository.save_manager as save_manager
import repository.vector_store as vector_store_module
import server
from app.agent_factory import reload_conversation_agent
from app.consolidation.flow import memory_consolidation_flow
from app.memory.indexer import rebuild_memory_index, rebuild_understanding_index
from eval import metrics
from eval.config import FIXTURES_DIR
from eval.sandbox import runtime_sandbox
from eval.schema import E2ECase
from repository.agent_files import read_agent_file
from repository.character_repo import character_repo
from repository.config import character_path, get_agent_names
from repository.history import append_message, load_conversation_history
from repository.memory_store import read_memory_jsonl, read_understandings
from repository.runtime_state import read_turn_counter, write_turn_counter


def _parse_sse(chunk: str) -> dict[str, Any] | None:
    for line in chunk.splitlines():
        if line.startswith("data: "):
            return json.loads(line[6:])
    return None


async def _run_sse_case(case: E2ECase) -> dict[str, Any]:
    events: list[dict[str, Any]] = []
    error = ""
    async with runtime_sandbox(FIXTURES_DIR / case.fixture):
        await rebuild_memory_index(clear_existing=True)
        for name in get_agent_names(include_narrator=True):
            reload_conversation_agent(name)
        character_repo.invalidate()

        old_last_choices = server._LAST_CHOICES_FILE
        old_schedule = memory_consolidation_flow.schedule_detect_and_consolidate
        server._LAST_CHOICES_FILE = Path(config.CHARACTERS_DIR) / "last_choices.json"
        memory_consolidation_flow.schedule_detect_and_consolidate = lambda _turn: None

        started = time.perf_counter()
        try:
            await server._settle_pending_state_update(cancel=True)
            server._invalidate_pending_choices(clear_saved=True)
            async for chunk in server._chat_stream(case.input):
                payload = _parse_sse(chunk)
                if payload is not None:
                    events.append(payload)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        finally:
            await server._settle_pending_state_update(cancel=True)
            server._invalidate_pending_choices(clear_saved=True)
            server._LAST_CHOICES_FILE = old_last_choices
            memory_consolidation_flow.schedule_detect_and_consolidate = old_schedule
        latency = time.perf_counter() - started

        history = load_conversation_history()
        visibility_ok = bool(history) and all(
            isinstance(message.get("visible_to"), list)
            and case.agent in message["visible_to"]
            and "narrator" in message["visible_to"]
            for message in history
        )
        history_persisted = any(
            message.get("role") == case.agent and message.get("content")
            for message in history
        ) and any(message.get("role") == "player" for message in history)
        turn_advanced = read_turn_counter() >= 1

        types = [event.get("type") for event in events]
        error_events = types.count("error")
        narrator_positions = [i for i, t in enumerate(types) if t == "narrator"]
        agent_positions = [i for i, t in enumerate(types) if t == "agent"]
        done_positions = [i for i, t in enumerate(types) if t == "done"]
        response_done_positions = [
            i for i, t in enumerate(types) if t == "response_done"
        ]
        order_ok = (
            bool(narrator_positions)
            and bool(agent_positions)
            and len(done_positions) == 1
            and types[-1] == "done"
            and min(narrator_positions) < min(agent_positions)
            and (
                not response_done_positions
                or max(agent_positions) < min(response_done_positions)
            )
            and (
                not response_done_positions
                or min(response_done_positions) < done_positions[0]
            )
            and error_events == 0
        )

    return {
        "id": case.id,
        "kind": "sse",
        "events": types,
        "order_ok": order_ok,
        "done_rate": done_positions == [len(types) - 1] if types else False,
        "agent_response": bool(agent_positions),
        "history_persisted": history_persisted,
        "visibility_ok": visibility_ok,
        "turn_advanced": turn_advanced,
        "error_events": error_events,
        "error": error,
        "latency_seconds": round(latency, 3),
        "ok": bool(order_ok and history_persisted and visibility_ok and turn_advanced and not error),
    }


async def _run_save_case(case: E2ECase) -> dict[str, Any]:
    async with runtime_sandbox(FIXTURES_DIR / case.fixture) as temp_root:
        chars = Path(config.CHARACTERS_DIR)
        (chars / ".story_id").write_text("wuxia", encoding="utf-8")
        write_turn_counter(3)
        await append_message(
            {
                "role": "player",
                "content": "测试玩家消息",
                "visible_to": [case.agent, "narrator"],
                "turn": 1,
            }
        )
        await append_message(
            {
                "role": "narrator",
                "content": "测试场景",
                "visible_to": [case.agent, "narrator"],
                "turn": 2,
            }
        )
        await append_message(
            {
                "role": case.agent,
                "content": "测试回应",
                "visible_to": [case.agent, "narrator"],
                "turn": 2,
            }
        )
        await rebuild_memory_index(clear_existing=True)

        old_chars = save_manager.CHARACTERS_DIR
        old_root = save_manager.PROJECT_ROOT
        save_manager.CHARACTERS_DIR = chars
        save_manager.PROJECT_ROOT = temp_root
        (temp_root / "saves").mkdir(exist_ok=True)

        status_before = read_agent_file(case.agent, "status.md")
        memory_before = [record.content for record in read_memory_jsonl(case.agent)]
        understanding_before = {
            key: item.content for key, item in read_understandings(case.agent).items()
        }
        raw_before = [
            (
                message.get("role"),
                message.get("content"),
                tuple(message.get("visible_to", [])),
                message.get("turn"),
            )
            for message in load_conversation_history()
        ]
        turn_before = read_turn_counter()

        export_path = None
        export_error = ""
        metadata: dict[str, Any] = {}
        restore_ok = False
        status_ok = memory_ok = understanding_ok = raw_ok = turn_ok = False
        vector_ok = False
        started = time.perf_counter()
        try:
            path, export_error = await save_manager.export_save_archive_with_detail()
            if path:
                export_path = Path(path)
                with zipfile.ZipFile(export_path, "r") as archive:
                    metadata = json.loads(
                        archive.read("metadata.json").decode("utf-8")
                    )

                (chars / case.agent / "status.md").write_text(
                    status_before + "\nMUTATED\n", encoding="utf-8"
                )
                restore_ok = await save_manager.import_save_archive(export_path.name)

                status_ok = read_agent_file(case.agent, "status.md") == status_before
                memory_ok = [
                    record.content for record in read_memory_jsonl(case.agent)
                ] == memory_before
                understanding_ok = {
                    key: item.content
                    for key, item in read_understandings(case.agent).items()
                } == understanding_before
                raw_ok = [
                    (
                        message.get("role"),
                        message.get("content"),
                        tuple(message.get("visible_to", [])),
                        message.get("turn"),
                    )
                    for message in load_conversation_history()
                ] == raw_before
                turn_ok = read_turn_counter() == turn_before

                await rebuild_memory_index(clear_existing=False)
                await rebuild_understanding_index()
                conn = sqlite3.connect(vector_store_module.DB_PATH)
                try:
                    count = conn.execute(
                        "SELECT COUNT(*) FROM EpisodeMemory WHERE memory_owner = ?",
                        (case.agent,),
                    ).fetchone()[0]
                finally:
                    conn.close()
                vector_ok = count == len(memory_before)
        except Exception as exc:
            export_error = export_error or f"{type(exc).__name__}: {exc}"
        finally:
            save_manager.CHARACTERS_DIR = old_chars
            save_manager.PROJECT_ROOT = old_root
        latency = time.perf_counter() - started

        metadata_ok = bool(
            metadata.get("agents")
            and metadata.get("story_id") == "wuxia"
            and metadata.get("turn") == turn_before
        )
        ok = bool(
            export_path
            and metadata_ok
            and restore_ok
            and status_ok
            and memory_ok
            and understanding_ok
            and raw_ok
            and turn_ok
            and vector_ok
            and not export_error
        )
        return {
            "id": case.id,
            "kind": "save_load",
            "export_ok": export_path is not None,
            "metadata_ok": metadata_ok,
            "restore_ok": restore_ok,
            "status_ok": status_ok,
            "memory_ok": memory_ok,
            "understanding_ok": understanding_ok,
            "raw_ok": raw_ok,
            "turn_ok": turn_ok,
            "vector_ok": vector_ok,
            "error": export_error,
            "latency_seconds": round(latency, 3),
            "ok": ok,
        }


async def _run_case(case: E2ECase) -> dict[str, Any]:
    if case.kind == "sse":
        return await _run_sse_case(case)
    return await _run_save_case(case)


def _aggregate(case_results: list[dict[str, Any]]) -> dict[str, Any]:
    sse_cases = [case for case in case_results if case["kind"] == "sse"]
    save_cases = [case for case in case_results if case["kind"] == "save_load"]

    def rate(name: str, flags: list[bool]) -> dict[str, Any]:
        return metrics.rate(name, flags).to_dict()

    def mean(name: str, values: list[float]) -> dict[str, Any]:
        return metrics.mean(name, values).to_dict()

    return {
        "suite": "e2e",
        "n_cases": len(case_results),
        "repeat": 1,
        "metrics": {
            "sse_order_rate": rate(
                "sse_order_rate", [bool(case["order_ok"]) for case in sse_cases]
            ),
            "sse_done_rate": rate(
                "sse_done_rate", [bool(case["done_rate"]) for case in sse_cases]
            ),
            "sse_agent_rate": rate(
                "sse_agent_rate", [bool(case["agent_response"]) for case in sse_cases]
            ),
            "history_persist_rate": rate(
                "history_persist_rate",
                [bool(case["history_persisted"]) for case in sse_cases],
            ),
            "visibility_rate": rate(
                "visibility_rate",
                [bool(case["visibility_ok"]) for case in sse_cases],
            ),
            "error_event_rate": rate(
                "error_event_rate",
                [case["error_events"] > 0 for case in sse_cases],
            ),
            "save_export_rate": rate(
                "save_export_rate",
                [bool(case["export_ok"]) for case in save_cases],
            ),
            "save_metadata_rate": rate(
                "save_metadata_rate",
                [bool(case["metadata_ok"]) for case in save_cases],
            ),
            "save_restore_rate": rate(
                "save_restore_rate",
                [bool(case["restore_ok"]) for case in save_cases],
            ),
            "save_status_rate": rate(
                "save_status_rate",
                [bool(case["status_ok"]) for case in save_cases],
            ),
            "save_memory_rate": rate(
                "save_memory_rate",
                [bool(case["memory_ok"]) for case in save_cases],
            ),
            "save_understanding_rate": rate(
                "save_understanding_rate",
                [bool(case["understanding_ok"]) for case in save_cases],
            ),
            "save_raw_rate": rate(
                "save_raw_rate",
                [bool(case["raw_ok"]) for case in save_cases],
            ),
            "save_turn_rate": rate(
                "save_turn_rate",
                [bool(case["turn_ok"]) for case in save_cases],
            ),
            "vector_rebuild_rate": rate(
                "vector_rebuild_rate",
                [bool(case["vector_ok"]) for case in save_cases],
            ),
            "scenario_pass_rate": rate(
                "scenario_pass_rate",
                [bool(case["ok"]) for case in case_results],
            ),
            "latency_seconds": mean(
                "latency_seconds",
                [float(case["latency_seconds"]) for case in case_results],
            ),
        },
        "cases": case_results,
    }


async def run_e2e_suite(cases: list[E2ECase]) -> dict[str, Any]:
    results = [await _run_case(case) for case in cases]
    return _aggregate(results)
