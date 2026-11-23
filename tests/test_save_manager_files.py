"""repository.save_manager 存档文件收集与安全检查测试。"""

from pathlib import Path

from repository.save_manager import _get_agent_save_files, _is_safe_save_filename


def test_is_safe_save_filename():
    assert _is_safe_save_filename("wuxia_abcd.zip")
    assert not _is_safe_save_filename("")
    assert not _is_safe_save_filename("a.txt")
    assert not _is_safe_save_filename("../evil.zip")
    assert not _is_safe_save_filename("a/b.zip")


def test_get_agent_save_files_character(tmp_path, monkeypatch):
    monkeypatch.setattr("repository.save_manager.character_path", lambda name, *sub: str(tmp_path / name / Path(*sub)))

    agent_dir = tmp_path / "shenqingwu"
    agent_dir.mkdir()
    (agent_dir / "soul.md").write_text("", encoding="utf-8")
    (agent_dir / "status.md").write_text("", encoding="utf-8")
    (agent_dir / "memory.jsonl").write_text("", encoding="utf-8")
    (agent_dir / "intents.json").write_text("[]", encoding="utf-8")

    files = _get_agent_save_files("shenqingwu")
    names = [Path(f).name for f in files]
    assert "soul.md" in names
    assert "status.md" in names
    assert "memory.jsonl" in names
    assert "intents.json" in names


def test_get_agent_save_files_narrator_raw(tmp_path, monkeypatch):
    monkeypatch.setattr("repository.save_manager.character_path", lambda name, *sub: str(tmp_path / name / Path(*sub)))

    narrator_dir = tmp_path / "narrator"
    raw_dir = narrator_dir / "raw"
    raw_dir.mkdir(parents=True)
    (raw_dir / "2026-04-03.jsonl").write_text("", encoding="utf-8")
    (narrator_dir / "soul.md").write_text("", encoding="utf-8")
    (narrator_dir / "pending_events.json").write_text("[]", encoding="utf-8")

    files = _get_agent_save_files("narrator")
    names = [Path(f).name for f in files]
    assert "2026-04-03.jsonl" in names
    assert "pending_events.json" in names
