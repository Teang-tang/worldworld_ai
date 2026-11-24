"""app.story_export 故事导出的纯逻辑测试。"""

from app.story_export import _strip_header, render_story_markdown


def test_strip_header_removes_heading():
    assert _strip_header("## 沈清梧\n（动作）对话") == "（动作）对话"
    assert _strip_header("## 顾易\n你好") == "你好"


def test_strip_header_without_heading():
    assert _strip_header("直接对话") == "直接对话"
    assert _strip_header("") == ""


def test_render_story_markdown_empty(monkeypatch):
    monkeypatch.setattr("app.story_export.load_conversation_history", lambda: [])
    assert render_story_markdown() == ""


def test_render_story_markdown_groups_and_renders(monkeypatch):
    msgs = [
        {
            "role": "narrator",
            "date": "4月3日 星期一",
            "time": "07:50",
            "location": "临江城码头",
            "scene_description": "晨雾从江面往岸上涌。",
            "targets": [],
        },
        {"role": "player", "content": "## 顾易\n（抱拳）在下初来乍到。"},
        {"role": "shenqingwu", "content": "## 沈清梧\n（目光落下）带路？"},
        {
            "role": "narrator",
            "date": "4月4日 星期一",
            "time": "08:00",
            "location": "医馆",
            "scene_description": "医馆里药香弥漫。",
            "targets": [],
        },
    ]
    monkeypatch.setattr("app.story_export.load_conversation_history", lambda: msgs)
    monkeypatch.setattr("app.story_export.read_player_name", lambda: "顾易")
    monkeypatch.setattr(
        "app.story_export._display_names",
        lambda: {"shenqingwu": "沈清梧"},
    )

    out = render_story_markdown("《沧澜江湖》")
    assert "# 《沧澜江湖》" in out
    assert "## 4月3日" in out
    assert "## 4月4日" in out  # 日期变化开新章
    assert "晨雾从江面往岸上涌" in out
    assert "**顾易**：（抱拳）在下初来乍到。" in out
    assert "**沈清梧**：（目光落下）带路？" in out
