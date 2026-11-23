"""存档/读档元数据与世界线树一致性测试。"""

import json
import zipfile
from pathlib import Path

from repository.save_manager import (
    _read_archive_metadata,
    _read_archive_turn,
    list_save_worldlines,
)


def _make_save_zip(path: Path, meta: dict, turn: int = 0) -> None:
    with zipfile.ZipFile(str(path), "w") as zf:
        zf.writestr("metadata.json", json.dumps(meta, ensure_ascii=False))
        if turn:
            zf.writestr(".turn_counter.json", json.dumps({"turn": turn}))


def test_read_archive_metadata_roundtrip(tmp_path):
    meta = {"save_id": "abc123", "story_id": "wuxia", "turn": 7, "title": "山巅之上"}
    zip_path = tmp_path / "wuxia_abc123.zip"
    _make_save_zip(zip_path, meta)
    assert _read_archive_metadata(zip_path)["save_id"] == "abc123"
    assert _read_archive_turn(_read_archive_metadata(zip_path), zip_path) == 7


def test_worldline_tree_builds_parent_child(tmp_path, monkeypatch):
    monkeypatch.setattr("repository.save_manager.PROJECT_ROOT", tmp_path)
    saves_dir = tmp_path / "saves"
    saves_dir.mkdir()

    # 根节点 + 子节点
    _make_save_zip(saves_dir / "wuxia_root.zip", {"save_id": "root", "story_id": "wuxia", "parent_save_id": None, "created_at": "2026-01-01T00:00:00"})
    _make_save_zip(saves_dir / "wuxia_child.zip", {"save_id": "child", "story_id": "wuxia", "parent_save_id": "root", "created_at": "2026-01-02T00:00:00"})

    worlds = list_save_worldlines()
    wuxia = next(w for w in worlds if w["story_id"] == "wuxia")
    assert wuxia["root_count"] == 1
    assert wuxia["save_count"] == 2
    root = wuxia["roots"][0]
    assert root["save_id"] == "root"
    assert len(root["children"]) == 1
    assert root["children"][0]["save_id"] == "child"


def test_worldline_orphan_detected(tmp_path, monkeypatch):
    monkeypatch.setattr("repository.save_manager.PROJECT_ROOT", tmp_path)
    saves_dir = tmp_path / "saves"
    saves_dir.mkdir()
    _make_save_zip(saves_dir / "wuxia_orphan.zip", {"save_id": "orphan", "story_id": "wuxia", "parent_save_id": "missing", "created_at": "2026-01-01T00:00:00"})

    worlds = list_save_worldlines()
    wuxia = next(w for w in worlds if w["story_id"] == "wuxia")
    assert wuxia["orphan_count"] == 1
    assert wuxia["orphans"][0]["parent_missing"] is True
