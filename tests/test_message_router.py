"""message_router 消息路由可见性与 turn 逻辑测试。"""

import pytest

from repository.message_router import MessageRouter


@pytest.fixture
def router(monkeypatch):
    r = MessageRouter()
    captured = {}

    async def fake_append(message):
        captured["message"] = message

    monkeypatch.setattr("repository.message_router.append_message", fake_append)
    monkeypatch.setattr("repository.message_router.read_turn_counter", lambda: 5)
    monkeypatch.setattr("repository.message_router.increment_turn_counter", lambda: 6)
    r._captured = captured
    return r


@pytest.mark.asyncio
async def test_broadcast_agent_response_keeps_turn(router):
    await router.broadcast_agent_response("shenqingwu", ["shenqingwu", "wenwan"], "回应")
    msg = router._captured["message"]
    assert msg["role"] == "shenqingwu"
    assert msg["turn"] == 5  # 角色发言沿用当前 turn，不递增
    assert "narrator" in msg["visible_to"]
    assert "shenqingwu" in msg["visible_to"]


@pytest.mark.asyncio
async def test_broadcast_narrator_output_increments_turn(router):
    await router.broadcast_narrator_output(["shenqingwu"], {"targets": ["shenqingwu"]})
    msg = router._captured["message"]
    assert msg["role"] == "narrator"
    assert msg["turn"] == 6  # 旁白发言开启新 turn
