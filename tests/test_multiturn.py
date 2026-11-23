"""多轮检索 query 构造测试（build_retrieval_queries）。"""

from app.memory_query_builder import build_retrieval_queries


def _narrator_msg(location):
    return {"role": "narrator", "location": location, "targets": [], "visible_to": ["shenqingwu"], "turn": 1}


def test_episode_query_uses_location_plus_input(monkeypatch):
    monkeypatch.setattr(
        "app.memory_query_builder.read_agent_file",
        lambda name, fn: "## 在意的事\n他为什么还不走" if fn == "status.md" else "",
    )
    q = build_retrieval_queries("shenqingwu", "问他一件事", [_narrator_msg("码头")])
    assert q.episode == "码头 问他一件事"  # location + user_input（_clip 将换行规范为空格）
    assert q.understanding == "问他一件事"  # 仅 user_input


def test_bm25_query_uses_concern_plus_input(monkeypatch):
    monkeypatch.setattr(
        "app.memory_query_builder.read_agent_file",
        lambda name, fn: "## 在意的事\n他为什么还不走" if fn == "status.md" else "",
    )
    q = build_retrieval_queries("shenqingwu", "问他一件事", [_narrator_msg("码头")])
    assert "他为什么还不走" in q.episode_bm25  # 在意的事 只进 BM25
    assert "问他一件事" in q.episode_bm25


def test_narrator_has_no_concern(monkeypatch):
    q = build_retrieval_queries("narrator", "场景推进", [_narrator_msg("客栈")])
    assert q.episode == "客栈 场景推进"


def test_location_falls_back_when_no_narrator():
    q = build_retrieval_queries("shenqingwu", "你好", [])
    assert q.episode == "你好"
