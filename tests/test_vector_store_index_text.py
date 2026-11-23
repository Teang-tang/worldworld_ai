"""vector_store 索引文本构造（纯逻辑）测试。"""

from models import EpisodeMemory

from repository.vector_store import _make_embed_text, VectorStore


def test_make_embed_text_joins_and_skips_empty():
    out = _make_embed_text("标题", ["kw1", "kw2"], "正文")
    assert "标题" in out
    assert "kw1、kw2" in out
    assert "正文" in out
    assert _make_embed_text("", [], "") == ""


def test_episode_embed_text_includes_metadata():
    ep = EpisodeMemory(
        date="4月3日", time="辰时", location="码头",
        participants="我、他", title="码头撞见", keywords=["码头"], content="事件内容",
    )
    out = VectorStore._embed_text(ep)
    assert "日期：4月3日" in out
    assert "地点：码头" in out
    assert "码头撞见" in out
    assert "事件内容" in out
