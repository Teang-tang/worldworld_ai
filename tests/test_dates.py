"""models.dates 游戏日期值对象的纯逻辑测试。"""

import pytest

from models.dates import (
    canonical_cn_date,
    game_day_diff,
    game_day_number,
    parse_cn_date,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("4月3日", (4, 3)),
        ("4月3日 08:00", (4, 3)),
        ("10月12日 星期一", (10, 12)),
        ("", None),
        ("3月", None),
        ("13月1日", None),  # 非法月份
        ("2月30日", None),  # 非法日期
    ],
)
def test_parse_cn_date(text, expected):
    assert parse_cn_date(text) == expected


def test_canonical_cn_date():
    assert canonical_cn_date("4月3日 08:00") == "4月3日"
    assert canonical_cn_date("不是日期") is None


def test_game_day_number_and_diff():
    assert game_day_number("1月1日") == 1
    assert game_day_diff("1月10日", "1月1日") == 9
    assert game_day_diff("1月1日", "1月10日") == 0  # 不回退到负数
    assert game_day_diff("", "1月1日") is None
