"""repository.llm.config LLM 配置解析测试。"""

from repository.llm.config import get_llm_config, _normalize_api_url


def test_normalize_api_url_strips_chat_completions():
    assert _normalize_api_url("https://api.example.com/v1/chat/completions") == "https://api.example.com/v1"
    assert _normalize_api_url("https://api.example.com/v1/") == "https://api.example.com/v1"


def test_get_llm_config_required_env(monkeypatch):
    monkeypatch.setenv("LLM_MODEL_ID", "deepseek-v4-flash")
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.delenv("LLM_API_URL", raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    config = get_llm_config()
    assert config["model_id"] == "deepseek-v4-flash"
    assert config["api_key"] == "sk-test"
    assert config["provider"] == "openai"  # 默认
    assert config["temperature"] > 0


def test_get_llm_config_missing_key_raises(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setenv("LLM_MODEL_ID", "m")
    import pytest

    with pytest.raises(ValueError):
        get_llm_config()


def test_get_llm_config_temperature_override(monkeypatch):
    monkeypatch.setenv("LLM_MODEL_ID", "m")
    monkeypatch.setenv("LLM_API_KEY", "k")
    config = get_llm_config(temperature=0.3)
    assert config["temperature"] == 0.3
