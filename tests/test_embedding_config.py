"""repository.llm.embedding embedding 维度解析测试。"""

import importlib

from repository.llm import embedding


def test_parse_embed_dim_auto_variants():
    assert embedding._parse_embed_dim("auto") is None
    assert embedding._parse_embed_dim("default") is None
    assert embedding._parse_embed_dim("none") is None
    assert embedding._parse_embed_dim("") is None
    assert embedding._parse_embed_dim(None) is None


def test_parse_embed_dim_numeric():
    assert embedding._parse_embed_dim("1536") == 1536


def test_parse_embed_dim_invalid():
    import pytest

    with pytest.raises(ValueError):
        embedding._parse_embed_dim("abc")
    with pytest.raises(ValueError):
        embedding._parse_embed_dim("-1")


def test_embed_dim_module_constant(monkeypatch):
    monkeypatch.setenv("EMBEDDING_DIM", "auto")
    importlib.reload(embedding)
    assert embedding.EMBED_DIM is None
    monkeypatch.setenv("EMBEDDING_DIM", "768")
    importlib.reload(embedding)
    assert embedding.EMBED_DIM == 768
