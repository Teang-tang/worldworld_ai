"""repository.llm.rerank rerank 客户端归一化逻辑测试。"""

import pytest

from repository.llm.rerank import rerank


def test_rerank_minmax_normalization(monkeypatch):
    import httpx

    class FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "results": [
                    {"index": 0, "relevance_score": 0.1},
                    {"index": 1, "relevance_score": 0.9},
                    {"index": 2, "relevance_score": 0.5},
                ]
            }

    def fake_post(*args, **kwargs):
        return FakeResp()

    monkeypatch.setattr(httpx, "post", fake_post)
    candidates = [{"content": "a"}, {"content": "b"}, {"content": "c"}]
    out = rerank("q", candidates, top_n=3)
    # 归一化后最高分 0.9→1.0 排第一
    assert out[0]["content"] == "b"
    assert out[0]["relevance"] == pytest.approx(1.0)
    assert out[-1]["content"] == "a"
