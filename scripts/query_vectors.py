#!/usr/bin/env python3
"""向量库查询脚本（memory-only schema）

Usage:
    uv run python scripts/query_vectors.py list                 # 总览
    uv run python scripts/query_vectors.py show <agent> [date]  # 查看内容
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from repository.memory_store import read_memory_jsonl, read_understandings
from repository.config import get_agent_names


def list_overview() -> None:
    print(f"{'角色':<16} {'记忆数':>6} {'理解数':>6}")
    print("-" * 34)
    for name in get_agent_names(include_narrator=False):
        memories = read_memory_jsonl(name)
        understandings = read_understandings(name)
        print(f"{name:<16} {len(memories):>6} {len(understandings):>6}")


def show_agent(agent_name: str, date: str | None = None) -> None:
    for ep in read_memory_jsonl(agent_name):
        if date and date not in ep.date:
            continue
        print(f"\n[{ep.date}] {ep.title or '(无标题)'}  (importance={ep.importance})")
        print(f"  地点: {ep.location}  在场: {ep.participants}")
        print(f"  {ep.content}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "list":
        list_overview()
    elif cmd == "show":
        show_agent(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    else:
        print(__doc__)
