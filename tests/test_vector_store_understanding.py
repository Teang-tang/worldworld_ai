"""repository.vector_store Understanding 表操作测试（离线，不涉及 embedding）。"""

import pytest

from repository.vector_store import VectorStore


@pytest.mark.asyncio
async def test_delete_understanding_without_schema_is_silent(tmp_path, monkeypatch):
    monkeypatch.setattr("repository.vector_store.DB_PATH", str(tmp_path / "v.sqlite"))
    store = VectorStore()
    # 表未创建时 delete 静默返回，不报错
    await store.delete_understanding("nonexistent-id")
    await store.close()


@pytest.mark.asyncio
async def test_update_understanding_links_without_schema_is_silent(tmp_path, monkeypatch):
    monkeypatch.setattr("repository.vector_store.DB_PATH", str(tmp_path / "v.sqlite"))
    store = VectorStore()
    await store.update_understanding_links("uid", ["ep1", "ep2"])
    await store.close()
