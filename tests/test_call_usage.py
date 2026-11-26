"""调用采集 contextvar 测试。"""

from repository import call_usage


def test_record_call_is_noop_without_recorder():
    call_usage.record_call(kind="llm")


def test_record_call_forwards_payload():
    captured = []
    token = call_usage.set_call_recorder(captured.append)
    try:
        call_usage.record_call(kind="llm", input_tokens=3)
    finally:
        call_usage.reset_call_recorder(token)

    assert captured == [{"kind": "llm", "input_tokens": 3}]
