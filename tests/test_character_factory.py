"""app.character_factory 角色孵化校验与 soul 拼装测试。"""

import pytest

from app.character_factory import (
    _build_soul_md,
    _validate_creation_character_id,
    _validate_spec,
)
from app.llm_schema import LLMNewCharacterProfile, LLMNewCharacterRequest


def test_validate_spec_requires_background_hint():
    assert _validate_spec(LLMNewCharacterRequest(background_hint="一句话")) is None
    assert _validate_spec(LLMNewCharacterRequest(background_hint="")) is not None


def test_validate_character_id(monkeypatch):
    monkeypatch.setattr("app.character_factory.get_agent_names", lambda **k: ["narrator"])
    assert _validate_creation_character_id("shenqingwu") is None
    assert _validate_creation_character_id("") is not None
    assert _validate_creation_character_id("narrator") is not None  # 保留名
    assert _validate_creation_character_id("a" * 33) is not None  # 过长
    assert _validate_creation_character_id("shenqingwu") is None  # 已存在名由 schema 层校验


def test_build_soul_md_has_six_sections():
    creation = LLMNewCharacterProfile(
        character_id="shenqingwu",
        display_name="沈清梧",
        identity="大师姐",
        goal="把门派撑起来\n\n想有人不因她身份先下定论",
        past=["一条过去"],
        habits=["一条习惯"],
        reactions=["一条反应"],
        voice=["一句台词"],
    )
    soul = _build_soul_md(creation)
    assert "<role>沈清梧</role>" in soul
    assert "<identity>" in soul
    assert "<goal>" in soul
    assert "<past>" in soul
    assert "<habits>" in soul
    assert "<reactions>" in soul
    assert "<voice>" in soul


def test_build_soul_md_skips_empty_sections():
    creation = LLMNewCharacterProfile(
        character_id="wenwan", display_name="温晚", identity="医女", goal="守医馆",
    )
    soul = _build_soul_md(creation)
    assert "<past>" not in soul
    assert "<voice>" not in soul
