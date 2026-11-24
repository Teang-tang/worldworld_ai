"""故事导出：把对话历史渲染成一卷可读的小说（Markdown）。

纯格式化、不调 LLM——把 raw 历史的旁白场景与角色对话按游戏日期分章，
渲染成 Markdown 小说。可作为后续「小说化润色」的输入。
"""

from __future__ import annotations

from models.character import get_display_name
from models.dates import canonical_cn_date
from repository.agent_files import read_agent_file
from repository.config import get_agent_names
from repository.history import load_conversation_history
from repository.narrator_output import extract_narrator_output
from repository.runtime_state import read_player_name


def _display_names() -> dict[str, str]:
    """构建 agent_name → 显示名 的映射。"""
    names: dict[str, str] = {}
    for agent_name in get_agent_names(include_narrator=False):
        soul = read_agent_file(agent_name, "soul.md")
        names[agent_name] = get_display_name(agent_name, soul) or agent_name
    return names


def _strip_header(content: str) -> str:
    """去掉内容开头的 `## 名字` 标题行，返回剩余正文。"""
    lines = (content or "").strip().split("\n")
    if lines and lines[0].startswith("## "):
        return "\n".join(lines[1:]).strip()
    return (content or "").strip()


def render_story_markdown(title: str = "《沧澜江湖》") -> str:
    """把 raw 对话历史渲染成小说 Markdown；无历史返回空串。

    分章规则：旁白每次推进到新日期，就开一个新章节；旁白的场景描述作为
    章内散文，角色/玩家的发言作为对话行。
    """
    messages = load_conversation_history()
    if not messages:
        return ""

    player_name = read_player_name() or "玩家"
    names = _display_names()

    lines: list[str] = [f"# {title}", ""]
    current_date = ""

    for msg in messages:
        role = msg.get("role", "")
        payload = extract_narrator_output(msg)

        if role == "narrator":
            date = canonical_cn_date(str(payload.get("date", ""))) or ""
            scene = (payload.get("scene_description") or "").strip()
            if not scene:
                # 开场消息等无结构化字段时，回退到 content
                scene = str(msg.get("content") or "").strip()
            if date and date != current_date:
                current_date = date
                lines.append(f"## {date}")
                lines.append("")
            if scene:
                lines.append(f"> {scene}")
                lines.append("")
        elif role == "player":
            content = _strip_header(str(msg.get("content", "")))
            if content:
                lines.append(f"**{player_name}**：{content}")
                lines.append("")
        else:
            content = _strip_header(str(msg.get("content", "")))
            if content:
                display = names.get(role, role)
                lines.append(f"**{display}**：{content}")
                lines.append("")

    return "\n".join(lines)
