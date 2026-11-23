"""离线世界推进：旁白跳跃时间时，生成角色在这段时间里的主动性行为。

当玩家让故事快进（"等到晚上""明天再来"），旁白会推进 date/time。本模块检测这种
时间跳跃，并调用 proactivity agent 生成角色主动做的事（送信、上门、完成任务等），
以【角色名：事件名】写入旁白的待触发事件队列；下一轮旁白读队列时自然浮出水面。

只在检测到明显时间跳跃时触发（跨天，或同日跳跃 ≥ 2 小时），避免每轮多一次 LLM 调用。
"""

from __future__ import annotations

import re

from app.agent_factory import get_proactivity_agent
from app.llm_schema import LLMNarratorOutput, LLMProactivityOutput
from repository.sdk_runner import run_app_agent
from repository.llm.config import get_llm_config
from repository.log_config.routing import routing_logger
from models import status_fields
from repository import intent_queue
from repository.agent_files import read_agent_file
from repository.config import get_agent_names
from repository.history import load_conversation_history
from repository.narrator_output import extract_narrator_output
from repository.status_file import extract_status_field
from models.character import get_display_name
from models.dates import game_day_number

# 同日时间跳跃阈值（小时）：早上→晚上、辰时→午时 都会触发
_SAME_DAY_GAP_HOURS = 2

# 时段关键词 → 近似小时
_DAY_PART_HOUR = {
    "深夜": 23, "夜里": 22, "夜": 21, "晚上": 20, "傍晚": 18, "黄昏": 18,
    "下午": 15, "午时": 12, "中午": 12, "正午": 12, "上午": 10,
    "早上": 8, "清晨": 6, "早晨": 6,
}
# 时辰单字 → 近似小时（辰时=7-9点，取中点 8）
_SHICHEN_HOUR = {
    "子": 0, "丑": 2, "寅": 4, "卯": 6, "辰": 8, "巳": 10,
    "午": 12, "未": 14, "申": 16, "酉": 18, "戌": 20, "亥": 22,
}


def _time_hour(time_text: str) -> int | None:
    """把时间字符串解析成近似小时（0-23），无法识别返回 None。"""
    if not time_text:
        return None
    text = time_text.strip()
    m = re.match(r"^(\d{1,2}):", text)
    if m:
        hour = int(m.group(1))
        return hour if 0 <= hour < 24 else None
    for kw, hour in _DAY_PART_HOUR.items():
        if kw in text:
            return hour
    for ch, hour in _SHICHEN_HOUR.items():
        if ch + "时" in text:
            return hour
    return None


def detect_time_gap(
    prev_date: str, prev_time: str, new_date: str, new_time: str
) -> tuple[bool, str]:
    """判断时间是否发生跳跃。返回 (是否跳跃, 跳跃描述)。"""
    prev_day = game_day_number(prev_date)
    new_day = game_day_number(new_date)

    if prev_day is not None and new_day is not None:
        if new_day - prev_day >= 1:
            return True, f"从 {prev_date} {prev_time} 到 {new_date} {new_time}"
        if new_day == prev_day:
            prev_h = _time_hour(prev_time)
            new_h = _time_hour(new_time)
            if prev_h is not None and new_h is not None and new_h - prev_h >= _SAME_DAY_GAP_HOURS:
                return True, f"从 {prev_time} 到 {new_time}"

    # 日期解析失败时，退回时间时段判断
    prev_h = _time_hour(prev_time)
    new_h = _time_hour(new_time)
    if prev_h is not None and new_h is not None and new_h - prev_h >= _SAME_DAY_GAP_HOURS:
        return True, f"从 {prev_time} 到 {new_time}"
    return False, ""


def _previous_narrator_output() -> dict:
    """读取上一轮旁白的结构化输出（当前轮的旁白此时尚未写入 raw）。"""
    raw_messages = load_conversation_history(turns=5)
    for msg in reversed(raw_messages):
        payload = extract_narrator_output(msg)
        if payload:
            return payload
    return {}


def _format_characters_for_proactivity() -> str:
    """提取各角色的目标/身份/心境/在意的事/打算/关系，供 proactivity 判断主动性。"""
    blocks: list[str] = []
    for agent_name in get_agent_names(include_narrator=False):
        status_content = read_agent_file(agent_name, "status.md")
        soul_content = read_agent_file(agent_name, "soul.md")
        display_name = get_display_name(agent_name, soul_content)
        lines: list[str] = []
        goal_match = re.search(r"<goal>(.*?)</goal>", soul_content or "", re.S)
        if goal_match:
            lines.append(f"深层目标：{' '.join(goal_match.group(1).split())}")
        for field in status_fields.CHARACTER_STATUS_FIELDS:
            value = extract_status_field(status_content, field).strip()
            if value:
                lines.append(f"{field}：{value}")
        relation = " ".join(extract_status_field(status_content, status_fields.PLAYER_RELATION).split())
        if relation:
            lines.append(f"{status_fields.PLAYER_RELATION}：{relation}")
        plans = intent_queue.read_queue(agent_name, status_fields.PLANS)
        if plans:
            lines.append(f"{status_fields.PLANS}：{'；'.join(plans)}")
        content = "\n".join(lines) if lines else "（暂无）"
        blocks.append(f"【{agent_name} / {display_name}】\n{content}")
    return "\n\n".join(blocks) if blocks else "无"


def _build_proactivity_payload(
    gap_description: str, narrator_output: LLMNarratorOutput
) -> str:
    """构造 proactivity agent 的 user payload。"""
    characters = _format_characters_for_proactivity()
    present = "、".join(narrator_output.present_characters) or "无"
    current_scene = f"地点：{narrator_output.location}；在场：{present}"
    return "\n\n---\n\n".join(
        [
            f"<time_gap>\n{gap_description}\n</time_gap>",
            f"<characters_status>\n{characters}\n</characters_status>",
            f"<current_scene>\n{current_scene}\n</current_scene>",
        ]
    )


async def run_offline_progression(narrator_output: LLMNarratorOutput) -> None:
    """检测时间跳跃；若有，生成角色主动性事件并写入旁白待触发事件队列。"""
    prev = _previous_narrator_output()
    if not prev:
        return  # 首轮（无上一轮旁白）跳过

    jumped, gap_description = detect_time_gap(
        str(prev.get("date", "")),
        str(prev.get("time", "")),
        narrator_output.date,
        narrator_output.time,
    )
    if not jumped:
        return

    routing_logger.info(f"[proactivity] 检测到时间跳跃：{gap_description}")

    config = get_llm_config()
    try:
        output = await run_app_agent(
            get_proactivity_agent(),
            _build_proactivity_payload(gap_description, narrator_output),
            LLMProactivityOutput,
            workflow_name="worldworld_ai_proactivity",
            usage_agent="proactivity",
            model_name=config["model_id"],
        )
    except Exception as e:
        routing_logger.error(f"[proactivity] 调用失败: {e}")
        return

    for event in output.proactive_events:
        if not event.strip():
            continue
        result = intent_queue.add("narrator", status_fields.PENDING_EVENTS, event)
        if result is not None:
            routing_logger.info(f"[proactivity] 新增待触发事件: {event[:60]}")
