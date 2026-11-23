"""app.conversation_flow 一次性编排胶水测试。"""

import pytest

from app.conversation_flow import bootstrap_new_characters
from app.character_factory import CreatedCharacterInfo
from app.llm_schema import LLMNewCharacterRequest


@pytest.mark.asyncio
async def test_bootstrap_no_specs_returns_targets_unchanged(monkeypatch):
    targets, created = await bootstrap_new_characters([], ["shenqingwu"])
    assert targets == ["shenqingwu"]
    assert created == []


@pytest.mark.asyncio
async def test_bootstrap_appends_created_ids(monkeypatch):
    async def fake_create(spec):
        return CreatedCharacterInfo(character_id="newgirl", display_name="新角色", identity="医女")

    monkeypatch.setattr("app.conversation_flow.create_character", fake_create)
    spec = LLMNewCharacterRequest(background_hint="一个新角色")
    targets, created = await bootstrap_new_characters([spec], ["shenqingwu"])
    assert targets == ["shenqingwu", "newgirl"]
    assert created[0].character_id == "newgirl"
