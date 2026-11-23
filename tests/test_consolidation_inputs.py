"""app.consolidation.inputs 整理流程 prompt 组装测试。"""

from app.consolidation.inputs import (
    build_episode_closure_payload,
    build_memory_owner_block,
    render_raw_history,
)


def test_render_raw_history_filters_by_visible_to():
    msgs = [
        {"role": "narrator", "content": "场景", "turn": 1, "visible_to": ["shenqingwu"]},
        {"role": "shenqingwu", "content": "回应", "turn": 1, "visible_to": ["shenqingwu"]},
        {"role": "wenwan", "content": "不该看到", "turn": 1, "visible_to": ["wenwan"]},
    ]
    out = render_raw_history(msgs, visible_to="shenqingwu")
    assert "回应" in out
    assert "不该看到" not in out


def test_render_raw_history_turn_range():
    msgs = [
        {"role": "player", "content": "t1", "turn": 1, "visible_to": ["shenqingwu"]},
        {"role": "player", "content": "t3", "turn": 3, "visible_to": ["shenqingwu"]},
        {"role": "player", "content": "t5", "turn": 5, "visible_to": ["shenqingwu"]},
    ]
    out = render_raw_history(msgs, turn_ge=2, turn_le=4)
    assert "[turn=3]" in out
    assert "t1" not in out and "t5" not in out


def test_build_memory_owner_block_contains_owner(monkeypatch):
    monkeypatch.setattr(
        "app.consolidation.inputs.read_agent_file",
        lambda name, fname: "<role>沈清梧</role>" if fname == "soul.md" else "",
    )
    out = build_memory_owner_block("shenqingwu")
    assert "沈清梧" in out
    assert "我 = 沈清梧" in out
    assert "他 = 玩家" in out


def test_build_episode_closure_payload():
    out = build_episode_closure_payload("[turn=1] 旁白: 场景")
    assert out == "<recent_history>\n[turn=1] 旁白: 场景\n</recent_history>"
