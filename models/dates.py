"""游戏日期工具：中文日期解析 / day-of-year / 天数差 / 武侠纪年。纯函数，无 I/O。

日期有两种纪法并存：
- 数字纪法：`4月3日`（内部存储、检索、recency 计算的规范形式）
- 武侠纪法：`槐月初三`（月份雅称 + 初X纪日，叙事与 UI 展示用）

`parse_cn_date` 两者都能解析，`canonical_cn_date` 统一归一到数字纪法，
`to_wuxia_date` 把数字转回武侠纪法。
"""

import re
from datetime import datetime

# 农历月份雅称 → 数字月（1-12）
_MONTH_ALIASES: dict[str, int] = {
    "正月": 1, "杏月": 2, "桃月": 3, "槐月": 4, "榴月": 5, "荷月": 6,
    "兰月": 7, "桂月": 8, "菊月": 9, "阳月": 10, "冬月": 11, "腊月": 12,
}
_NUM_TO_MONTH_ALIAS: dict[int, str] = {v: k for k, v in _MONTH_ALIASES.items()}

_CN_NUM: dict[str, int] = {
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}
_CN_DAY_DIGITS = "一二三四五六七八九十"


def _parse_cn_day(text: str) -> int | None:
    """把 初一~初十 / 十一~十九 / 二十~二十九 / 三十 解析成整数（1-30）。"""
    s = (text or "").strip()
    if not s:
        return None
    if s.startswith("初"):
        return _CN_NUM.get(s[1:2])
    if s.startswith("三十"):
        return 30
    if s.startswith("二十"):
        rest = s[2:3]
        return 20 if not rest else 20 + _CN_NUM.get(rest, 0)
    if s.startswith("廿"):
        rest = s[1:2]
        return 20 if not rest else 20 + _CN_NUM.get(rest, 0)
    if s.startswith("十"):
        rest = s[1:2]
        return 10 if not rest else 10 + _CN_NUM.get(rest, 0)
    return None


def _int_to_cn_day(day: int) -> str:
    """把整数（1-30）转成 初一~初十 / 十一~十九 / 二十~三十。"""
    if 1 <= day <= 10:
        return "初" + _CN_DAY_DIGITS[day - 1]
    if 11 <= day <= 19:
        return "十" + _CN_DAY_DIGITS[day - 11]
    if day == 20:
        return "二十"
    if 21 <= day <= 29:
        return "二十" + _CN_DAY_DIGITS[day - 21]
    if day == 30:
        return "三十"
    return str(day)


def parse_cn_date(date_text: str) -> tuple[int, int] | None:
    """解析中文日期为 (月, 日)。支持 `4月3日` 与 `槐月初三` 两种纪法。"""
    text = (date_text or "").strip()

    # 数字纪法：4月3日 / 4月3日 08:00
    m = re.search(r"(\d{1,2})月(\d{1,2})日", text)
    if m:
        month, day = int(m.group(1)), int(m.group(2))
        try:
            datetime(2000, month, day)
        except ValueError:
            return None
        return month, day

    # 武侠纪法：槐月初三（月份雅称 + 纪日）
    for alias, month in _MONTH_ALIASES.items():
        idx = text.find(alias)
        if idx >= 0:
            day = _parse_cn_day(text[idx + len(alias):])
            if day is not None:
                return month, day
            return None
    return None


def canonical_cn_date(date_text: str) -> str | None:
    """将中文日期文本规范化为数字纪法 `X月X日`（内部存储/检索用）。"""
    parsed = parse_cn_date(date_text)
    if parsed is None:
        return None
    month, day = parsed
    return f"{month}月{day}日"


def to_wuxia_date(month: int, day: int) -> str:
    """把 (月, 日) 转成武侠纪法，如 (4, 3) → `槐月初三`（展示用）。"""
    alias = _NUM_TO_MONTH_ALIAS.get(month, f"{month}月")
    return f"{alias}{_int_to_cn_day(day)}"


def game_day_number(date_text: str) -> int | None:
    """将游戏日期映射到固定年份中的 day-of-year，便于比较天数差。"""
    parsed = parse_cn_date(date_text)
    if parsed is None:
        return None
    month, day = parsed
    return datetime(2000, month, day).timetuple().tm_yday


def game_day_diff(current_date: str, past_date: str) -> int | None:
    """返回两个游戏日期的天数差；若无法解析返回 None。"""
    current_day = game_day_number(current_date)
    past_day = game_day_number(past_date)
    if current_day is None or past_day is None:
        return None
    return max(current_day - past_day, 0)
