#!/usr/bin/env python3
"""向量库重建脚本 - 重建角色的长期记忆向量数据库

Usage:
    uv run python scripts/rebuild_vectors.py             # 重建所有角色
    uv run python scripts/rebuild_vectors.py shenqingwu  # 重建指定角色
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv()

from app.memory.indexer import rebuild_memory_index
from repository.vector_store import vector_store


async def main(agent_name: str | None) -> None:
    if agent_name:
        print(f"重建角色 {agent_name} 的向量索引...")
    else:
        print("重建所有角色的向量索引...")
    await rebuild_memory_index(agent_name=agent_name)
    await vector_store.close()
    print("完成。")


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else None
    asyncio.run(main(name))
