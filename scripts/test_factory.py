"""使用 spec 手动跑一次 character_factory，对照输出质量。"""

import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv()

from app.agent_factory import get_character_factory_agent
from app.character_factory import _build_factory_user_message, _build_soul_md
from app.llm_schema import LLMNewCharacterProfile, LLMNewCharacterRequest
from repository.sdk_runner import run_structured_agent
from repository.config import AGENT_RUN_TIMEOUT_SECONDS


SPEC = LLMNewCharacterRequest(
    name_hint="",
    background_hint="临江城东市的绸缎庄女掌柜，与玩家有过一面之缘。说话温婉精明，替人藏过一些不便明说的东西。",
    initial_location="东市绸缎庄",
)


async def main() -> None:
    agent = get_character_factory_agent()
    user = _build_factory_user_message(SPEC)
    print("=== factory user message ===\n", user, "\n")
    output = await run_structured_agent(
        agent=agent,
        user_input=user,
        output_type=LLMNewCharacterProfile,
        timeout_seconds=AGENT_RUN_TIMEOUT_SECONDS,
        workflow_name="agentgal_character_factory",
        trace_metadata={"agent_name": "character_factory"},
        usage_agent="character_factory",
        usage_phase="agent_run",
        model_name="test",
    )
    print("=== 生成角色 ===\n", output.model_dump_json(indent=2))
    print("\n=== soul.md ===\n", _build_soul_md(output))


if __name__ == "__main__":
    asyncio.run(main())
