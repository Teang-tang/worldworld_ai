"""端到端延迟基准：直接消费 /api/chat 背后的 SSE 流。

为什么这么测：
- 不走 HTTP。uvicorn + 客户端的网络栈会引入与本项目无关的抖动，
  要测的是「一次玩家输入的编排链路耗时」，不是框架开销。
- 分阶段打点。端到端总时延不可优化，真正可优化的是「玩家多久能看到第一个字」
  与「用户多久能再次输入」，所以必须拆开测。

指标定义：
- ttfb   : 玩家消息发出 → 第一个 SSE 事件（narrator 场景描述）产出。这是体感延迟。
- t_agent: → 第一个角色台词产出（真正开始读故事）。
- t_free : → response_done（前端解锁输入框，用户可再次操作）。
- t_total: → done（含 choices 生成 + state_updater 落盘，属于后台收尾）。

用法：
    python -m scripts.bench_latency --turns 20
    python -m scripts.bench_latency --turns 20 --mode participate
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(_PROJECT_ROOT / ".env")

from eval.config import FIXTURES_DIR  # noqa: E402
from eval.sandbox import runtime_sandbox  # noqa: E402
from eval.telemetry import UsageCollector  # noqa: E402
from repository.call_usage import reset_call_recorder, set_call_recorder  # noqa: E402

# 覆盖常见玩家行为：闲聊 / 动作 / 位移 / 时间跳转 / 多目标
DEFAULT_INPUTS = [
    "（走到沈清梧面前）师姐，今日的剑练得如何？",
    "我想去临江城看看。",
    "（等到晚上）",
    "苏姑娘，别来无恙。",
    "温姑娘，可有空替我把把脉？",
    "（转身离开，去找沈清梧）",
    "方才那位镖师说的是真的吗？",
    "（低头看着手里的信，没有作声）",
    "明天再说吧。",
    "你为什么一直不肯说？",
]


def _percentiles(values: list[float]) -> dict[str, float]:
    ordered = sorted(values)
    n = len(ordered)

    def _p(pct: float) -> float:
        # 与 eval/telemetry.py 同口径：ceil 取位，避免小样本插值造假精度
        rank = max(1, int(-(-pct / 100 * n // 1)))
        return ordered[min(n - 1, rank - 1)]

    return {
        "mean": statistics.fmean(ordered),
        "p50": _p(50),
        "p95": _p(95),
        "min": ordered[0],
        "max": ordered[-1],
    }


def _parse_events(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for line in raw.splitlines():
        if not line.startswith("data: "):
            continue
        try:
            payload = json.loads(line[6:])
        except json.JSONDecodeError:
            continue
        events.append((str(payload.get("type", "")), payload))
    return events


def _call_breakdown(collector: UsageCollector) -> dict[str, dict[str, dict[str, float]]]:
    """按调用类型 / agent 汇总每次调用的延迟。

    端到端里程碑只能告诉你「哪一段慢」，拆到单次调用才能回答「慢在谁身上」：
    例如首字时间里的 narrator 调用、离线推进、新角色孵化分别占多少。
    """
    groups: dict[str, dict[str, list[float]]] = {"llm": {}, "embedding": {}, "rerank": {}}
    for entry in collector.entries:
        kind = str(entry.get("kind") or "")
        if kind not in groups:
            continue
        label = str(entry.get("usage_agent") or entry.get("label") or entry.get("model") or "unknown")
        groups[kind].setdefault(label, []).append(float(entry.get("latency_seconds", 0.0) or 0.0))

    breakdown: dict[str, dict[str, dict[str, float]]] = {}
    for kind, by_label in groups.items():
        if not by_label:
            continue
        breakdown[kind] = {
            label: {"n": len(values), **_percentiles(values)}
            for label, values in sorted(by_label.items(), key=lambda item: -statistics.fmean(item[1]))
        }
    return breakdown


async def _run_turn(message: str, mode: str) -> dict[str, object]:
    """跑一轮，记录各里程碑相对起点的耗时。"""
    # 延迟 import：sandbox 必须先重定向路径常量，server 才能 import
    from server import _chat_stream

    started = time.perf_counter()
    stamps: dict[str, float] = {}
    event_types: list[str] = []
    agent_count = 0
    error: str | None = None

    try:
        async for chunk in _chat_stream(message, mode):
            elapsed = time.perf_counter() - started
            for etype, _payload in _parse_events(chunk):
                event_types.append(etype)
                if etype == "narrator" and "narrator" not in stamps:
                    stamps["narrator"] = elapsed
                elif etype == "agent":
                    agent_count += 1
                    stamps.setdefault("first_agent", elapsed)
                    stamps["last_agent"] = elapsed
                elif etype == "response_done" and "response_done" not in stamps:
                    stamps["response_done"] = elapsed
                elif etype == "done" and "done" not in stamps:
                    stamps["done"] = elapsed
    except Exception as exc:  # noqa: BLE001 - 基准脚本需要记录而非中断整批
        error = f"{type(exc).__name__}: {exc}"

    total = time.perf_counter() - started
    return {
        "message": message,
        "mode": mode,
        "ttfb": stamps.get("narrator"),
        "first_agent": stamps.get("first_agent"),
        "last_agent": stamps.get("last_agent"),
        "t_free": stamps.get("response_done"),
        "t_total": stamps.get("done", total),
        "agents": agent_count,
        "events": event_types,
        "error": error,
    }


async def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        # 重定向到文件时保持逐行刷新，长跑时能看到进度
        sys.stdout.reconfigure(line_buffering=True)
    parser = argparse.ArgumentParser(description="端到端延迟基准")
    parser.add_argument("--turns", type=int, default=20, help="跑多少轮对话")
    parser.add_argument("--mode", default="participate", choices=["participate", "observe"])
    parser.add_argument("--warmup", type=int, default=1, help="预热轮数（不计入统计）")
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument(
        "--parallel-turns",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="覆盖 agent.parallel_turns（不改 config.toml 也能对比两种模式）",
    )
    args = parser.parse_args()

    fixture = FIXTURES_DIR / "wuxia_retrieval"
    if not fixture.exists():
        print(f"[ERROR] 找不到 fixture: {fixture}")
        return 2

    print(f"[bench] turns={args.turns} warmup={args.warmup} mode={args.mode}")
    print(f"[bench] sandbox={fixture}（不污染 data/runtime）\n")

    results: list[dict[str, object]] = []
    collector = UsageCollector()
    recorder_token = set_call_recorder(collector.record)
    try:
        async with runtime_sandbox(fixture) as sandbox_path:
            # 沙箱只复制 characters/，向量库是空的。不重建索引的话检索会直接短路返回空，
            # embedding / 向量召回 / rerank 的开销就被排除在计时之外，首角色台词会偏乐观。
            from app.memory.indexer import rebuild_memory_index, rebuild_understanding_index

            print("[bench] 重建向量索引（让检索与重排真实参与计时）...")
            await rebuild_memory_index(clear_existing=True)
            await rebuild_understanding_index()

            if args.parallel_turns is not None:
                import server as server_module

                server_module.AGENT_PARALLEL_TURNS = args.parallel_turns
                print(f"[bench] parallel_turns={args.parallel_turns}（覆盖 config.toml）")

            # 轮数可能超过输入模板，循环复用
            plan = [DEFAULT_INPUTS[i % len(DEFAULT_INPUTS)] for i in range(args.warmup + args.turns)]
            for idx, message in enumerate(plan):
                rec = await _run_turn(message, args.mode)
                if idx < args.warmup:
                    print(f"[warmup {idx + 1}/{args.warmup}] t_total={float(rec['t_total']):.2f}s")
                    continue
                results.append(rec)
                n = len(results)
                print(
                    f"[{n:2d}/{args.turns}] ttfb={rec['ttfb']} first_agent={rec['first_agent']} "
                    f"t_free={rec['t_free']} t_total={float(rec['t_total']):.2f} "
                    f"agents={rec['agents']} err={rec['error']}"
                )
            print(f"\n[bench] sandbox path = {sandbox_path}")
    finally:
        reset_call_recorder(recorder_token)

    ok = [r for r in results if not r["error"]]
    failed = [r for r in results if r["error"]]
    print(f"\n[bench] 成功 {len(ok)} / 失败 {len(failed)}")

    summary: dict[str, object] = {"turns": len(ok), "failed": len(failed), "stages": {}}
    print("\n" + "=" * 66)
    print(f"{'stage':<16}{'mean':>9}{'p50':>9}{'p95':>9}{'min':>9}{'max':>9}")
    print("-" * 66)
    for key, label in (
        ("ttfb", "ttfb(首字)"),
        ("first_agent", "首角色台词"),
        ("t_free", "response_done"),
        ("t_total", "done(全链路)"),
    ):
        values = [float(r[key]) for r in ok if r.get(key) is not None]
        if not values:
            print(f"{label:<16}{'n/a':>9}")
            continue
        stats = _percentiles(values)
        summary["stages"][key] = {"n": len(values), **stats}
        print(
            f"{label:<16}{stats['mean']:>9.2f}{stats['p50']:>9.2f}"
            f"{stats['p95']:>9.2f}{stats['min']:>9.2f}{stats['max']:>9.2f}"
        )
    print("=" * 66)

    if ok:
        agent_counts = [int(r["agents"]) for r in ok]
        summary["agents_per_turn"] = {
            "mean": statistics.fmean(agent_counts),
            "max": max(agent_counts),
        }
        print(f"\n每轮被唤起角色数：mean={statistics.fmean(agent_counts):.2f} max={max(agent_counts)}")

        ttfb_v = float(summary["stages"]["ttfb"]["p50"])  # type: ignore[index]
        total_v = float(summary["stages"]["t_total"]["p50"])  # type: ignore[index]
        if total_v > 0:
            share = ttfb_v / total_v * 100
            summary["ttfb_share_of_total_p50"] = round(share, 1)
            print(f"首字时延占全链路 p50 的 {share:.1f}%")

    breakdown = _call_breakdown(collector)
    summary["call_breakdown"] = breakdown
    for kind, rows in breakdown.items():
        print(f"\n[bench] {kind} 调用拆解（n=调用次数，单位秒）")
        print(f"{'label':<24}{'n':>5}{'mean':>10}{'p50':>10}{'p95':>10}")
        for label, stats in rows.items():
            print(
                f"{label:<24}{int(stats['n']):>5}{stats['mean']:>10.2f}"
                f"{stats['p50']:>10.2f}{stats['p95']:>10.2f}"
            )

    if failed:
        print("\n[bench] 失败样例：")
        for r in failed[:5]:
            print(f"  - {r['message'][:30]} → {r['error']}")

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps({"summary": summary, "runs": results}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"\n[bench] 结果已写入 {args.json_out}")

    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
