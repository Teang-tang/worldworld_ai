"""app.memory.retrieval 召回格式化与 recency 权重测试。"""

from app.memory.retrieval import (
    _format_retrieved_memory,
    _format_retrieved_understanding,
    apply_recency,
    _distance_to_relevance,
)


def test_distance_to_relevance():
    assert _distance_to_relevance(0.0) == 1.0
    assert _distance_to_relevance(2.0) == 0.0
    assert _distance_to_relevance(1.0) == 0.5


def test_format_retrieved_memory_with_metadata():
    item = {
        "date": "4月3日",
        "title": "码头撞见",
        "time": "辰时",
        "location": "码头",
        "participants": "我、他",
        "content": "在码头撞见了一个人。",
    }
    out = _format_retrieved_memory(item)
    assert out.startswith("## 4月3日")
    assert "**标题**：码头撞见" in out
    assert "在码头撞见了一个人。" in out


def test_format_retrieved_memory_content_only():
    out = _format_retrieved_memory({"content": "只有内容"})
    assert out == "只有内容"


def test_format_retrieved_understanding():
    assert _format_retrieved_understanding({"subject": "我和他的相处方式", "content": "结论"}) == "## 我和他的相处方式\n结论"
    assert _format_retrieved_understanding({"content": ""}) == ""


def test_apply_recency_orders_by_score():
    candidates = [
        {"id": "a", "content": "旧", "date": "1月1日", "last_recalled_at": "1月1日", "relevance": 0.5, "importance": 3},
        {"id": "b", "content": "新", "date": "4月3日", "last_recalled_at": "4月3日", "relevance": 0.5, "importance": 3},
    ]
    ranked = apply_recency(candidates, "4月3日")
    assert ranked[0]["id"] == "b"  # 更新近的排前
    assert "score" in ranked[0]
