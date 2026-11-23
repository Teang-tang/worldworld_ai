"""旧文件 → understanding.jsonl 迁移逻辑测试。"""

import pytest

from scripts.migrate_to_understandings import _collect_legacy, migrate_agent


def test_collect_legacy_gathers_files(monkeypatch):
    monkeypatch.setattr(
        "scripts.migrate_to_understandings.read_agent_file",
        lambda name, fn: {"growth.md": "成长内容", "user.md": "", "relations.md": "关系内容"}.get(fn, ""),
    )
    out = _collect_legacy("shenqingwu")
    assert "### growth.md" in out
    assert "成长内容" in out
    assert "### relations.md" in out
    assert "user.md" not in out  # 空文件不收集


@pytest.mark.asyncio
async def test_migrate_skips_when_understanding_exists(monkeypatch):
    monkeypatch.setattr(
        "scripts.migrate_to_understandings.read_understandings",
        lambda name: {"u1": object()},
    )
    monkeypatch.setattr(
        "scripts.migrate_to_understandings._collect_legacy",
        lambda name: "不该被读取",
    )
    called = []
    monkeypatch.setattr(
        "scripts.migrate_to_understandings.get_understanding_patch_agent",
        lambda: called.append("agent") or None,
    )
    await migrate_agent("shenqingwu")
    assert called == []  # 已有 understanding 时不应调 LLM
