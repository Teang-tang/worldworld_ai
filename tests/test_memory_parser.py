"""记忆文本解析测试（历史命名，对应 memory_store.normalize / parse_jsonl_line）。"""

from repository.memory_store import normalize, parse_jsonl_line, serialize_episode
from models import EpisodeMemory


def test_normalize_fixes_literal_newline():
    raw = "## 4月3日\\n- **地点**：码头"
    out = normalize(raw)
    assert "\\n" not in out
    assert "## 4月3日" in out


def test_normalize_strips_html_comments():
    out = normalize("<!-- 注释 -->内容")
    assert "注释" not in out
    assert "内容" in out


def test_normalize_collapses_blank_lines():
    out = normalize("a\n\n\n\nb")
    assert "\n\n\n\n" not in out


def test_parse_and_serialize_roundtrip():
    ep = EpisodeMemory(id="x", date="4月3日", content="内容", keywords=["码头"])
    parsed = parse_jsonl_line(serialize_episode(ep))
    assert parsed is not None
    assert parsed.id == "x"
    assert parsed.content == "内容"


def test_parse_jsonl_line_skips_invalid():
    assert parse_jsonl_line("") is None
    assert parse_jsonl_line("not json") is None
