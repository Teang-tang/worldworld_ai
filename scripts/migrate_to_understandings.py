#!/usr/bin/env python3
"""把旧文件（growth.md / user.md / relations.md）迁移为 understanding.jsonl。

一次性迁移：读取旧文件体系（角色磁盘上可能仍残留这些文件），经 LLM 转为
understanding.jsonl 条目。幂等：已有 understanding.jsonl 的角色会跳过。
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv()

from repository.config import get_agent_names, character_path
from repository.agent_files import read_agent_file
from repository.memory_store import read_understandings, write_understandings
from app.agent_factory import get_understanding_patch_agent
from app.llm_schema import LLMUnderstandingPatch
from repository.sdk_runner import run_structured_agent
from repository.config import AGENT_RUN_TIMEOUT_SECONDS
from app.consolidation.flow import _apply_understanding_patch

_LEGACY_FILES = ("growth.md", "user.md", "relations.md")


def _collect_legacy(agent_name: str) -> str:
    blocks = []
    for filename in _LEGACY_FILES:
        text = read_agent_file(agent_name, filename).strip()
        if text:
            blocks.append(f"### {filename}\n{text}")
    return "\n\n".join(blocks)


async def migrate_agent(agent_name: str) -> None:
    if read_understandings(agent_name):
        print(f"{agent_name}: 已有 understanding.jsonl，跳过")
        return
    legacy = _collect_legacy(agent_name)
    if not legacy:
        print(f"{agent_name}: 无旧文件，跳过")
        return
    user = f"<existing_entries>\n（尚无）\n</existing_entries>\n\n<new_record>\n{legacy}\n</new_record>"
    output = await run_structured_agent(
        agent=get_understanding_patch_agent(),
        user_input=user,
        output_type=LLMUnderstandingPatch,
        timeout_seconds=AGENT_RUN_TIMEOUT_SECONDS,
        workflow_name="agentgal_migration",
        trace_metadata={"agent_name": agent_name},
        usage_agent=agent_name,
        usage_phase="migration",
        model_name="migration",
    )
    result = _apply_understanding_patch(agent_name, {}, output)
    if result.updated:
        write_understandings(agent_name, result.updated)
        print(f"{agent_name}: 迁移 {len(result.updated)} 条 understanding")
    else:
        print(f"{agent_name}: 未产出 understanding")


async def main() -> None:
    for name in get_agent_names(include_narrator=False):
        await migrate_agent(name)


if __name__ == "__main__":
    asyncio.run(main())
