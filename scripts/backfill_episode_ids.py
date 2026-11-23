"""一次性脚本：给 memory.jsonl 中没有 id 的条目补齐稳定 UUID。"""

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from repository.config import get_agent_names
from repository.memory_store import (
    memory_jsonl_path,
    parse_jsonl_line,
    serialize_episode,
)


def backfill(agent_name: str) -> int:
    path = memory_jsonl_path(agent_name)
    if not path.exists():
        return 0
    lines = path.read_text(encoding="utf-8").splitlines()
    changed = 0
    out: list[str] = []
    for line in lines:
        record = parse_jsonl_line(line)
        if record is not None and not record.id:
            record = record.model_copy(update={"id": uuid.uuid4().hex})
            changed += 1
        out.append(serialize_episode(record) if record is not None else line)
    if changed:
        path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return changed


if __name__ == "__main__":
    total = 0
    for name in get_agent_names(include_narrator=False):
        n = backfill(name)
        total += n
        print(f"{name}: 补齐 {n} 条")
    print(f"共补齐 {total} 条 id")
