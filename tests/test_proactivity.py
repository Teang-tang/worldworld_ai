"""app.proactivity 离线推进的时间跳跃检测测试。"""

from app.proactivity import _time_hour, detect_time_gap


def test_time_hour_parses_hhmm():
    assert _time_hour("08:00") == 8
    assert _time_hour("20:30") == 20


def test_time_hour_parses_day_part():
    assert _time_hour("晚上") == 20
    assert _time_hour("清晨") == 6


def test_time_hour_parses_shichen():
    assert _time_hour("辰时") == 8
    assert _time_hour("午时") == 12


def test_time_hour_unrecognized():
    assert _time_hour("") is None
    assert _time_hour("不知道几点") is None


def test_detect_time_gap_cross_day():
    jumped, desc = detect_time_gap("4月3日", "辰时", "4月4日", "辰时")
    assert jumped is True
    assert "4月3日" in desc and "4月4日" in desc


def test_detect_time_gap_same_day_significant():
    assert detect_time_gap("4月3日", "早上", "4月3日", "晚上")[0] is True
    assert detect_time_gap("4月3日", "08:00", "4月3日", "20:00")[0] is True


def test_detect_time_gap_no_jump():
    assert detect_time_gap("4月3日", "辰时", "4月3日", "辰时")[0] is False
    assert detect_time_gap("4月3日", "辰时", "4月3日", "巳时")[0] is True  # 2 小时边界


def test_detect_time_gap_unparseable_date_falls_back_to_time():
    assert detect_time_gap("", "早上", "", "晚上")[0] is True
    assert detect_time_gap("", "早上", "", "早上")[0] is False
