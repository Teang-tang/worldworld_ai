"""将旧 memory.md 一次性迁移为 memory.jsonl。

用法:
    uv run python scripts/migrate_memory_to_jsonl.py [--dry-run] [--agent NAME]

迁移后：
- memory.md 被重命名为 memory.md.bak
- 新写入的 memory.jsonl 可直接被 consolidation / indexer 使用
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from repository.config import get_agent_names, character_path
from repository.memory_store import append_memory_records
from models import EpisodeMemory


def _parse_memory_md(text: str) -> list[EpisodeMemory]:
    """把 memory.md 的 ## 日期段切成 EpisodeMemory（不含 id/owner，交给写路径补齐）。"""
    import re
    episodes: list[EpisodeMemory] = []
    for m in re.finditer(r"^##\s+(.+?)\n(.*?)(?=^##\s|\Z)", text, re.MULTILINE | re.DOTALL):
        date = m.group(1).strip()
        body = m.group(2).strip()
        if not body:
            continue
        episodes.append(EpisodeMemory(date=date, content=body))
    return episodes


def migrate(agent_name: str, dry_run: bool) -> None:
    md_path = Path(character_path(agent_name, "memory.md"))
    if not md_path.exists():
        print(f"{agent_name}: 无 memory.md，跳过")
        return
    episodes = _parse_memory_md(md_path.read_text(encoding="utf-8"))
    print(f"{agent_name}: 从 memory.md 解析到 {len(episodes)} 条记忆")
    if dry_run:
        for ep in episodes:
            print(f"  [{ep.date}] {ep.content[:40]}...")
        return
    append_memory_records(agent_name, episodes)
    md_path.rename(md_path.with_suffix(".md.bak"))
    print(f"{agent_name}: 已写入 memory.jsonl，原文件重命名为 memory.md.bak")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--agent", default=None)
    args = parser.parse_args()
    agents = [args.agent] if args.agent else get_agent_names(include_narrator=False)
    for name in agents:
        migrate(name, args.dry_run)
