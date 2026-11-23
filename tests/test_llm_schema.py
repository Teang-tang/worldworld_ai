"""app.llm_schema LLM 结构化输出契约的校验测试。"""

import pytest
from pydantic import ValidationError

from app.llm_schema import (
    LLMCharacterOutput,
    LLMEpisodeMemory,
    LLMNarratorOutput,
    LLMNewCharacterProfile,
)


def test_character_output_defaults():
    out = LLMCharacterOutput(content="hi", memory="")
    assert out.status == {}
    assert out.triggered == []
    assert out.add_event == []


def test_narrator_output_requires_target_or_new_character():
    base = {
        "targets": [],
        "date": "4月3日 星期一",
        "time": "08:00",
        "location": "临江城码头",
        "present_characters": {"玩家": "码头"},
        "scene_description": "雾气未散",
        "new_characters": [],
    }
    with pytest.raises(ValidationError):
        LLMNarratorOutput(**base)  # 既无 targets 也无 new_characters
    assert LLMNarratorOutput(**{**base, "targets": ["shenqingwu"]}).targets == ["shenqingwu"]


def test_new_character_profile_id_must_be_lower_ascii():
    base = {
        "character_id": "shenqingwu",
        "display_name": "沈清梧",
        "identity": "云隐剑派大师姐",
        "goal": "把门派撑起来",
    }
    assert LLMNewCharacterProfile(**base).character_id == "shenqingwu"
    with pytest.raises(ValidationError):
        LLMNewCharacterProfile(**{**base, "character_id": "沈清梧"})
    with pytest.raises(ValidationError):
        LLMNewCharacterProfile(**{**base, "character_id": "ShenQingWu"})


def test_episode_memory_importance_clamped():
    mem = LLMEpisodeMemory(
        date="4月3日",
        time="08:00",
        location="码头",
        participants="我、他",
        keywords=["码头"],
        importance=99,
        content="事件",
    )
    assert mem.importance == 5
    assert LLMEpisodeMemory(
        date="4月3日", time="08:00", location="码头", participants="我", importance=0, content="x"
    ).importance == 1
