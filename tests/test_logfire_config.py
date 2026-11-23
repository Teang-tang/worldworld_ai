"""repository.log_config.logfire 初始化静默跳过测试。"""

from repository.log_config import logfire


def test_setup_logfire_silently_skips_when_not_installed(monkeypatch):
    def fake_import(name):
        raise ImportError("no logfire")

    import builtins

    monkeypatch.setattr(builtins, "__import__", lambda name, *a, **k: fake_import(name) if name == "logfire" else __import__(name, *a, **k))
    logfire._configured = False
    logfire.setup_logfire()
    assert logfire._configured is True  # 标记为已处理，后续不再重试
