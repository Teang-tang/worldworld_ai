"""repository.memory_store JSONL 读写与 normalize 的测试。"""

from models import EpisodeMemory

from repository.memory_store import (
    append_memory_records,
    normalize,
    parse_jsonl_line,
    read_memory_jsonl,
    serialize_episode,
)


def test_normalize_fixes_literal_newline_and_heading():
    raw = "## 4月3日\\n- **地点**：码头\\n- 内容：撞见了他"
    normalized = normalize(raw)
    assert "\\n" not in normalized
    assert "## 4月3日" in normalized


def test_parse_and_serialize_roundtrip():
    ep = EpisodeMemory(
        id="abc",
        date="4月3日",
        content="码头撞见",
        memory_owner="shenqingwu",
        keywords=["码头"],
    )
    line = serialize_episode(ep)
    parsed = parse_jsonl_line(line)
    assert parsed is not None
    assert parsed.id == "abc"
    assert parsed.memory_owner == "shenqingwu"


def test_parse_jsonl_line_skips_invalid():
    assert parse_jsonl_line("") is None
    assert parse_jsonl_line("not json") is None
    assert parse_jsonl_line("{bad json") is None


def test_append_memory_records_injects_owner_and_id(tmp_path, monkeypatch):
    from repository import memory_store

    monkeypatch.setattr(
        memory_store, "memory_jsonl_path", lambda name: tmp_path / "memory.jsonl"
    )
    ep = EpisodeMemory(date="4月3日", content="一条记忆")
    appended = append_memory_records("shenqingwu", [ep])
    assert len(appended) == 1
    assert appended[0].memory_owner == "shenqingwu"
    assert appended[0].id
    records = read_memory_jsonl("shenqingwu")
    assert len(records) == 1
    assert records[0].id == appended[0].id
