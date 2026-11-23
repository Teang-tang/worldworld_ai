"""repository.vector_store sqlite-vec 建库与删除测试（离线，不涉及 embedding）。"""

import pytest

from repository.vector_store import VectorStore, vector_store


@pytest.fixture
def fresh_store(tmp_path, monkeypatch):
    monkeypatch.setattr("repository.vector_store.DB_PATH", str(tmp_path / "vectors.sqlite"))
    store = VectorStore()
    yield store


@pytest.mark.asyncio
async def test_create_schema_and_close(fresh_store):
    await fresh_store._create_schema(embedding_dim=8)
    db = await fresh_store._get_db()
    row = await (await db.execute("SELECT name FROM sqlite_master WHERE name='EpisodeMemory'")).fetchone()
    assert row is not None
    await fresh_store.close()


@pytest.mark.asyncio
async def test_delete_nonexistent_agent_returns_true(fresh_store):
    # 表尚未创建时 delete 直接视为成功（无索引可删）
    ok = await fresh_store.delete("nobody")
    assert ok is True
    await fresh_store.close()


@pytest.mark.asyncio
async def test_delete_all_agents_empty_input(fresh_store):
    result = await fresh_store.delete_all_agents([])
    assert result == {}
    await fresh_store.close()
