"""app.narrator_service state_updater 写回编排测试。"""

from app.narrator_service import NarratorService
from app.llm_schema import LLMStateUpdate


def test_format_characters_status_includes_goal(monkeypatch):
    monkeypatch.setattr("app.narrator_service.get_agent_names", lambda **k: ["shenqingwu"])
    monkeypatch.setattr(
        "app.narrator_service.read_agent_file",
        lambda name, fname: {
            "status.md": "# 状态\n## 身份\n大师姐\n## 心境\n警惕\n",
            "soul.md": "<role>沈清梧</role>\n<goal>把门派撑起来\n\n想有人接受她</goal>",
        }[fname],
    )
    monkeypatch.setattr("app.narrator_service.intent_queue.read_queue", lambda name, sec: [])
    out = NarratorService._format_characters_status()
    assert "深层目标" in out
    assert "沈清梧" in out
    assert "大师姐" in out


def test_apply_state_updates_removes_and_adds_events(monkeypatch):
    events = {}

    class FakeResult(dict):
        pass

    monkeypatch.setattr(
        "app.narrator_service.update_status",
        lambda name, field, content: FakeResult(file="status.md", target=field, operation="replace"),
    )
    monkeypatch.setattr(
        "app.narrator_service.update_status_allow_new_field",
        lambda name, field, content: FakeResult(file="status.md", target=field, operation="replace"),
    )
    monkeypatch.setattr("app.narrator_service.intent_queue.remove", lambda name, sec, ev: events.setdefault("remove", ev))
    monkeypatch.setattr("app.narrator_service.intent_queue.add", lambda name, sec, ev: events.setdefault("add", ev))

    out = LLMStateUpdate(
        narrative_focus="新焦点",
        triggered=["沈清梧：山巅上的约"],
        add_event=["【沈清梧：新的约定】明日 渡口"],
    )
    NarratorService()._apply_state_updates(out)
    assert events["remove"] == "沈清梧：山巅上的约"
    assert events["add"] == "【沈清梧：新的约定】明日 渡口"
