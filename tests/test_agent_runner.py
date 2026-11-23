"""repository.sdk_runner 结构化 Agent 运行层测试。"""

import pytest

from repository.sdk_runner import run_structured_agent, _matches_output_type
from app.llm_schema import LLMChoices, LLMCharacterOutput


def test_matches_output_type_union_and_generic():
    assert _matches_output_type(LLMChoices(choices=[]), LLMChoices)
    assert _matches_output_type({"a": 1}, dict[str, int])
    assert _matches_output_type(LLMCharacterOutput(content="x", memory=""), LLMCharacterOutput)
    assert not _matches_output_type("str", LLMChoices)


class _FakeAgent:
    def __init__(self, output):
        self._output = output

    async def run(self, user_input, metadata=None):
        class _R:
            output = self._output
            response = "raw"
        return _R()


@pytest.mark.asyncio
async def test_run_structured_agent_returns_output():
    agent = _FakeAgent(LLMChoices(choices=["a", "b"]))
    out = await run_structured_agent(
        agent=agent,
        user_input="hi",
        output_type=LLMChoices,
        timeout_seconds=5,
        workflow_name="test",
        trace_metadata=None,
        usage_agent="test",
        usage_phase="test",
        model_name="test",
    )
    assert out.choices == ["a", "b"]


@pytest.mark.asyncio
async def test_run_structured_agent_retries_then_raises():
    calls = {"n": 0}

    class _FlakyAgent:
        async def run(self, user_input, metadata=None):
            calls["n"] += 1
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        await run_structured_agent(
            agent=_FlakyAgent(),
            user_input="hi",
            output_type=LLMChoices,
            timeout_seconds=5,
            workflow_name="test",
            trace_metadata=None,
            usage_agent="test",
            usage_phase="test",
            model_name="test",
            max_attempts=3,
        )
    assert calls["n"] == 3
