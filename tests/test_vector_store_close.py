"""repository.vector_store close() 清理测试。"""

import pytest

from repository.vector_store import VectorStore


@pytest.mark.asyncio
async def test_close_resets_state(tmp_path, monkeypatch):
    monkeypatch.setattr("repository.vector_store.DB_PATH", str(tmp_path / "v.sqlite"))
    store = VectorStore()
    await store._create_schema(embedding_dim=4)
    assert store._db is not None
    assert store._tables_initialized is True

    await store.close()
    assert store._db is None
    assert store._tables_initialized is False
    assert store._write_lock is None


@pytest.mark.asyncio
async def test_close_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr("repository.vector_store.DB_PATH", str(tmp_path / "v.sqlite"))
    store = VectorStore()
    await store.close()  # 未打开时关闭也不报错
    await store.close()
