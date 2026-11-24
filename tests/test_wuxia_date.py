"""models.dates 武侠纪年（月份雅称 + 初X纪日）的转换测试。"""

import pytest

from models.dates import (
    canonical_cn_date,
    game_day_diff,
    parse_cn_date,
    to_wuxia_date,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("槐月初三", (4, 3)),
        ("阳月十二", (10, 12)),
        ("腊月三十", (12, 30)),
        ("榴月二十", (5, 20)),
        ("桂月二十一", (8, 21)),
        ("4月3日", (4, 3)),  # 数字纪法仍兼容
        ("4月3日 08:00", (4, 3)),
    ],
)
def test_parse_cn_date_both_notations(text, expected):
    assert parse_cn_date(text) == expected


def test_canonical_always_numeric():
    assert canonical_cn_date("槐月初三") == "4月3日"
    assert canonical_cn_date("4月3日") == "4月3日"


@pytest.mark.parametrize(
    ("month", "day", "expected"),
    [
        (1, 1, "正月初一"),
        (4, 3, "槐月初三"),
        (10, 12, "阳月十二"),
        (12, 30, "腊月三十"),
        (5, 20, "榴月二十"),
    ],
)
def test_to_wuxia_date(month, day, expected):
    assert to_wuxia_date(month, day) == expected


def test_game_day_diff_works_across_notations():
    # 两种纪法混用也能正确算天数差
    assert game_day_diff("槐月初五", "槐月初三") == 2
    assert game_day_diff("4月5日", "槐月初三") == 2
