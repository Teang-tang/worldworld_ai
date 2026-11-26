"""评测运行时沙箱。

把 fixture 复制到临时目录，并把 repository/app 里 import 期固化的路径常量
重定向过去；退出时恢复并关闭 vector_store 连接。这样评测不会污染
data/runtime 与用户的真实世界线。
"""

from __future__ import annotations

import asyncio
import shutil
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import app.character_factory as character_factory_module
import app.memory.retrieval as retrieval_module
import repository.config as config
import repository.runtime_state as runtime_state
import repository.vector_store as vector_store_module
from eval.config import SANDBOX_DIR
from repository.character_repo import character_repo
from repository.runtime_state import read_player_name


async def _cleanup_sandbox(path: Path) -> None:
    """Windows 上 sqlite 句柄释放可能滞后，重试几次再放弃。"""
    for _ in range(5):
        try:
            shutil.rmtree(path)
            return
        except FileNotFoundError:
            return
        except OSError:
            await asyncio.sleep(0.2)
    shutil.rmtree(path, ignore_errors=True)


@asynccontextmanager
async def runtime_sandbox(fixture_dir: Path) -> AsyncIterator[Path]:
    """在临时 runtime 中执行评测，yield 临时根目录。"""
    fixture_dir = Path(fixture_dir)
    source = fixture_dir / "characters"
    if not source.is_dir():
        raise FileNotFoundError(f"fixture 缺少 characters/ 目录: {fixture_dir}")

    SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
    temp_root = Path(tempfile.mkdtemp(prefix="run_", dir=SANDBOX_DIR))
    characters_dir = temp_root / "characters"
    shutil.copytree(source, characters_dir)

    saved: dict[str, Any] = {
        "CHARACTERS_DIR": config.CHARACTERS_DIR,
        "RUNTIME_DIR": config.RUNTIME_DIR,
        "VECTOR_DB_PATH": vector_store_module.DB_PATH,
        "RETRIEVAL_DB_PATH": retrieval_module.DB_PATH,
        "RUNTIME_STATE_CHARACTERS_DIR": runtime_state.CHARACTERS_DIR,
        "CHARACTER_FACTORY_CHARACTERS_DIR": character_factory_module.CHARACTERS_DIR,
    }

    # 旧的全局连接可能指向真实 DB；先关掉，避免路径切换后仍复用旧句柄。
    await vector_store_module.vector_store.close()

    new_db_path = str(temp_root / "vectors.sqlite")
    config.CHARACTERS_DIR = characters_dir
    config.RUNTIME_DIR = temp_root
    vector_store_module.DB_PATH = new_db_path
    retrieval_module.DB_PATH = new_db_path
    runtime_state.CHARACTERS_DIR = characters_dir
    character_factory_module.CHARACTERS_DIR = characters_dir
    character_repo.invalidate()
    read_player_name.cache_clear()

    try:
        yield temp_root
    finally:
        await vector_store_module.vector_store.close()
        config.CHARACTERS_DIR = saved["CHARACTERS_DIR"]
        config.RUNTIME_DIR = saved["RUNTIME_DIR"]
        vector_store_module.DB_PATH = saved["VECTOR_DB_PATH"]
        retrieval_module.DB_PATH = saved["RETRIEVAL_DB_PATH"]
        runtime_state.CHARACTERS_DIR = saved["RUNTIME_STATE_CHARACTERS_DIR"]
        character_factory_module.CHARACTERS_DIR = saved[
            "CHARACTER_FACTORY_CHARACTERS_DIR"
        ]
        character_repo.invalidate()
        read_player_name.cache_clear()
        await _cleanup_sandbox(temp_root)
