"""app.agent_factory agent 装配与 system prompt 构建测试。"""

from app.agent_factory import build_system_prompt, _PROVIDER_REGISTRY


def test_provider_registry_has_expected_providers():
    assert "openai" in _PROVIDER_REGISTRY
    assert "google" in _PROVIDER_REGISTRY
    assert "anthropic" in _PROVIDER_REGISTRY
    assert "deepseek" in _PROVIDER_REGISTRY


def test_build_system_prompt_narrator(monkeypatch):
    monkeypatch.setattr("app.agent_factory.NARRATOR", "NARRATOR[{soul}]")
    out = build_system_prompt("narrator", "<role>旁白</role>")
    assert out == "NARRATOR[<role>旁白</role>]"


def test_build_system_prompt_character(monkeypatch):
    monkeypatch.setattr("app.agent_factory.CHARACTER", "C[{agent_name}|{display_name}|{status_fields}|{soul}]")
    monkeypatch.setattr(
        "app.agent_factory.get_allowed_fields",
        lambda name, ft: ["身份", "心境", "和玩家的关系", "在意的事", "打算"],
    )
    soul = "<role>沈清梧</role>\n<identity>大师姐</identity>"
    out = build_system_prompt("shenqingwu", soul)
    assert "shenqingwu" in out
    assert "沈清梧" in out
    assert "打算" not in out  # 排除的字段不进入白名单
