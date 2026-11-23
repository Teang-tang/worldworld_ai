"""app.memory.indexer 向量索引重建测试。"""

import pytest

from app.memory.indexer import rebuild_memory_index
from models import EpisodeMemory


@pytest.mark.asyncio
async def test_rebuild_memory_index(tmp_path, monkeypatch):
    monkeypatch.setattr("app.memory.indexer.get_agent_names", lambda **k: ["shenqingwu"])
    monkeypatch.setattr(
        "app.memory.indexer.memory_jsonl_path",
        lambda name: tmp_path / f"{name}.jsonl",
    )
    (tmp_path / "shenqingwu.jsonl").write_text("", encoding="utf-8")

    class FakeStore:
        async def delete(self, name):
            self.deleted = name

        async def delete_all_agents(self, names):
            self.deleted_all = names

        async def add_episodes(self, records, batch_size=64):
            self.records = records
            return len(records)

    store = FakeStore()
    monkeypatch.setattr("app.memory.indexer.vector_store", store)

    await rebuild_memory_index(agent_name="shenqingwu", clear_existing=True)
    assert store.deleted == "shenqingwu"
    assert store.records == []  # 空 jsonl 无记录


@pytest.mark.asyncio
async def test_rebuild_skips_missing_memory(tmp_path, monkeypatch):
    monkeypatch.setattr("app.memory.indexer.get_agent_names", lambda **k: ["nobody"])
    monkeypatch.setattr("app.memory.indexer.memory_jsonl_path", lambda name: tmp_path / f"{name}.jsonl")

    class FakeStore:
        async def delete_all_agents(self, names):
            pass

        async def add_episodes(self, records, batch_size=64):
            return 0

    monkeypatch.setattr("app.memory.indexer.vector_store", FakeStore())
    await rebuild_memory_index(clear_existing=False)
