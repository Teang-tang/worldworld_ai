"""故事导出：把对话历史渲染成一卷可读的小说（Markdown）。

两层能力：
1. render_story_markdown —— 纯格式化，不调 LLM，把 raw 历史按游戏日期分章渲染。
2. polish_story —— 逐章调用 novel_rewriter agent，把草稿润色成流畅的武侠小说正文。
"""

from __future__ import annotations

from app.agent_factory import get_novel_rewriter_agent
from repository.sdk_runner import run_text_agent
from repository.llm.config import get_llm_config
from repository.log_config.routing import routing_logger
from repository.config import AGENT_RUN_TIMEOUT_SECONDS
from models.character import get_display_name
from models.dates import canonical_cn_date, parse_cn_date, to_wuxia_date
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
            parsed = parse_cn_date(str(payload.get("date", "")))
            date = to_wuxia_date(*parsed) if parsed else ""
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
            if not current_date:
                # 日期章建立前的玩家消息（首轮玩家先于旁白）跳过，
                # 其内容会经角色回应/润色体现，避免在开场段落重复渲染。
                continue
            content = _strip_header(str(msg.get("content", "")))
            if content:
                lines.append(f"**{player_name}**：{content}")
                lines.append("")
        else:
            if not current_date:
                continue
            content = _strip_header(str(msg.get("content", "")))
            if content:
                display = names.get(role, role)
                lines.append(f"**{display}**：{content}")
                lines.append("")

    return "\n".join(lines)


def split_chapters(markdown: str) -> list[tuple[str, str]]:
    """把渲染好的 markdown 按 `## 日期` 章节标题切成 (日期, 正文) 列表。

    开头的 `# 标题` 不进入章节；无章节标题时返回空列表。
    """
    if not markdown:
        return []
    parts = markdown.split("\n## ")
    chapters: list[tuple[str, str]] = []
    for part in parts[1:]:
        first_line, _, body = part.partition("\n")
        if first_line.strip():
            chapters.append((first_line.strip(), body.strip()))
    return chapters


def _rewrite_chapter_payload(chapter_title: str, body: str) -> str:
    """构造 novel_rewriter 的 user payload（草稿正文）。"""
    return (
        f"请把下面这段「{chapter_title}」的故事草稿改写成流畅的武侠小说正文：\n\n"
        f"<rough_draft>\n{body}\n</rough_draft>"
    )


async def polish_story() -> str:
    """把渲染好的故事逐章润色成小说正文；失败章节降级为原文。"""
    markdown = render_story_markdown()
    if not markdown:
        return ""

    chapters = split_chapters(markdown)
    if not chapters:
        return markdown  # 无分章时直接返回原稿

    header = markdown.split("\n## ", 1)[0].strip()
    config = get_llm_config()

    polished_parts: list[str] = []
    for title, body in chapters:
        try:
            text = await run_text_agent(
                agent=get_novel_rewriter_agent(),
                user_input=_rewrite_chapter_payload(title, body),
                timeout_seconds=AGENT_RUN_TIMEOUT_SECONDS,
                workflow_name="worldworld_ai_story_polish",
                trace_metadata={"agent_name": "novel_rewriter", "chapter": title},
                usage_agent="novel_rewriter",
                usage_phase="story_polish",
                model_name=config["model_id"],
            )
        except Exception as e:
            routing_logger.error(f"[story_export] 润色章节 {title} 失败: {e}")
            text = body
        polished_parts.append(f"## {title}\n\n{text.strip()}")

    return f"{header}\n\n" + "\n\n".join(polished_parts) + "\n"
