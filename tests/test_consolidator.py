"""app.consolidation.flow 后台记忆整理流程测试。"""

import pytest

from app.consolidation.flow import MemoryConsolidationFlow


@pytest.mark.asyncio
async def test_consolidate_agent_skips_narrator():
    flow = MemoryConsolidationFlow()
    result = await flow.consolidate_agent("narrator", until_turn=5)
    assert result.skipped is True
    assert "旁白" in result.skip_reason


def test_collect_candidates_skips_empty_drafts(monkeypatch, tmp_path):
    flow = MemoryConsolidationFlow()
    monkeypatch.setattr("app.consolidation.flow.get_agent_names", lambda **k: ["shenqingwu", "wenwan"])
    monkeypatch.setattr(
        "app.consolidation.flow.read_memory_draft",
        lambda name: [{"turn": 2, "text": "x"}] if name == "shenqingwu" else [],
    )
    candidates, earliest = flow._collect_candidates()
    assert candidates == ["shenqingwu"]
    assert earliest == 2
