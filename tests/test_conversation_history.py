"""prompt_builder 高低水位历史窗口逻辑测试。"""

from app.prompt_builder import _apply_high_low_watermark


def _msgs(turns):
    return [{"turn": t, "content": str(t)} for t in turns]


def test_no_truncation_under_high():
    visible = _msgs([1, 2, 3, 4])
    anchor, kept, truncated = _apply_high_low_watermark(visible, 1, high=10, low=5)
    assert truncated is False
    assert len(kept) == 4
    assert anchor == 1


def test_truncation_keeps_last_low_turns():
    visible = _msgs(list(range(1, 21)))  # 20 distinct turns
    anchor, kept, truncated = _apply_high_low_watermark(visible, 1, high=10, low=4)
    assert truncated is True
    kept_turns = {m["turn"] for m in kept}
    assert kept_turns == {17, 18, 19, 20}  # 保留最近 4 个 distinct turn
    assert anchor == 17


def test_anchor_advances():
    visible = _msgs([5, 6, 7, 8])
    anchor, kept, truncated = _apply_high_low_watermark(visible, 5, high=10, low=4)
    assert truncated is False
    assert anchor == 5
    assert len(kept) == 4
