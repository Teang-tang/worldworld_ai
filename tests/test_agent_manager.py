"""会话 agent 注册表测试（历史命名，对应 app.agent_factory 的 agent 管理）。"""

from app import agent_factory


def test_reload_conversation_agent_populates_registry(monkeypatch):
    monkeypatch.setattr(agent_factory, "read_agent_file", lambda name, fn: "<role>沈清梧</role>")
    monkeypatch.setattr(agent_factory, "build_system_prompt", lambda name, soul: "sys")
    monkeypatch.setattr(
        agent_factory, "get_llm_config",
        lambda **k: {"model_id": "m", "api_key": "k", "api_url": "", "temperature": 1.0, "provider": "openai"},
    )

    built = []

    def fake_build(**kwargs):
        built.append(kwargs["name"])
        return object()

    monkeypatch.setattr(agent_factory, "_build_agent", fake_build)
    agent_factory._conversation_agents.clear()

    agent_factory.reload_conversation_agent("shenqingwu")
    assert "shenqingwu" in agent_factory._conversation_agents
    assert built == ["shenqingwu"]


def test_get_conversation_agent_returns_cached(monkeypatch):
    sentinel = object()
    agent_factory._conversation_agents["cached"] = sentinel
    monkeypatch.setattr(agent_factory, "reload_conversation_agent", lambda name: None)
    assert agent_factory.get_conversation_agent("cached") is sentinel


def test_initialize_conversation_agents_reloads_all(monkeypatch):
    monkeypatch.setattr(agent_factory, "get_agent_names", lambda **k: ["shenqingwu", "narrator"])
    reloaded = []
    monkeypatch.setattr(agent_factory, "reload_conversation_agent", lambda name: reloaded.append(name))
    agent_factory.initialize_conversation_agents()
    assert reloaded == ["shenqingwu", "narrator"]
