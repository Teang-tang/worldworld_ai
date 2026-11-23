"""prompt 构建测试（历史命名，对应 system/user message 构建）。"""

from app.agent_factory import build_system_prompt
from app.prompt_builder import build_user_message, build_characters_block, build_player_block


def test_build_system_prompt_character_excludes_plans(monkeypatch):
    monkeypatch.setattr(
        "app.agent_factory.get_allowed_fields",
        lambda name, ft: ["身份", "心境", "和玩家的关系", "在意的事", "打算"],
    )
    monkeypatch.setattr("app.agent_factory.CHARACTER", "{agent_name}|{display_name}|{status_fields}")
    soul = "<role>沈清梧</role>"
    out = build_system_prompt("shenqingwu", soul)
    assert "沈清梧" in out
    assert "打算" not in out


def test_build_characters_block(monkeypatch):
    monkeypatch.setattr(
        "app.prompt_builder.get_agent_names",
        lambda **k: ["shenqingwu"],
    )
    monkeypatch.setattr(
        "app.prompt_builder.read_agent_file",
        lambda name, fn: "<role>沈清梧</role>\n<identity>大师姐</identity>" if fn == "soul.md" else "",
    )
    out = build_characters_block(tag="fields")
    assert "<fields>" in out
    assert "shenqingwu: 沈清梧｜大师姐" in out


def test_build_player_block(monkeypatch):
    monkeypatch.setattr("app.prompt_builder.read_player_name", lambda: "顾易")
    out = build_player_block("你好")
    assert "<player>" in out
    assert "顾易" in out


def test_build_user_message_narrator_blocks(monkeypatch):
    monkeypatch.setattr("app.prompt_builder.build_history_transcript", lambda name, raw: ("历史", False))
    monkeypatch.setattr("app.prompt_builder.build_status_block", lambda name: "## 场景\n码头")
    monkeypatch.setattr("app.prompt_builder.build_player_block", lambda inp: "")
    monkeypatch.setattr("app.prompt_builder.build_characters_block", lambda tag="x": "")
    text, truncated = build_user_message("narrator", "玩家输入", "")
    assert "最近对话历史" in text
    assert "<status>" in text
    assert "玩家新消息：玩家输入" in text
    assert truncated is False
