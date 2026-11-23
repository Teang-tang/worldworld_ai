"""一次性迁移：把 status.md 里的「打算」/「待触发事件」段抽成 JSON 队列文件。

背景：打算 / 待触发事件 原先以 markdown ## 段存于 status.md，靠正则增删；现改为
类型化列表（intents.json / pending_events.json，见 repository.intent_queue）。本脚本：

- 角色 status.md：把「打算」段的 `- [ ] 【…】…` 抽进同目录 intents.json，并删除该段；
- 旁白 status.md：把「待触发事件」段抽进 pending_events.json，删除该段；
  并删除「和玩家的关系」段（已改为 prompt 渲染时现算，不再落盘）。
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from repository.config import get_agent_names, character_path


def _extract_items(section_text: str) -> list[str]:
    items = []
    for line in section_text.splitlines():
        line = line.strip()
        m = re.match(r"^-\s*\[[ x]\]\s*(.+)$", line)
        if m:
            items.append(m.group(1).strip())
    return items


def _strip_section(content: str, section: str) -> str:
    pattern = re.compile(rf"^##\s+{re.escape(section)}\s*\n(.*?)(?=^##\s|\Z)", re.MULTILINE | re.DOTALL)
    return pattern.sub("", content).rstrip() + "\n"


def migrate_agent(agent_name: str) -> None:
    path = Path(character_path(agent_name, "status.md"))
    if not path.exists():
        return
    content = path.read_text(encoding="utf-8")

    section = "打算" if agent_name != "narrator" else "待触发事件"
    filename = "intents.json" if agent_name != "narrator" else "pending_events.json"

    m = re.search(rf"^##\s+{section}\s*\n(.*?)(?=^##\s|\Z)", content, re.MULTILINE | re.DOTALL)
    if m:
        import json
        items = _extract_items(m.group(1))
        out = Path(character_path(agent_name, filename))
        out.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
        content = _strip_section(content, section)
        print(f"{agent_name}: 抽取 {len(items)} 条 → {filename}")

    if agent_name == "narrator":
        content = _strip_section(content, "和玩家的关系")

    path.write_text(content, encoding="utf-8")


if __name__ == "__main__":
    for name in get_agent_names(include_narrator=True):
        migrate_agent(name)
    print("迁移完成。")
