"""运行期调用用量采集钩子（评测用）。

默认不采集；eval 通过 contextvar 注入 collector 后，LLM / embedding / rerank
调用会各记录一条。生产运行没有 collector 时是零副作用。
"""

from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

UsageRecorder = Callable[[dict[str, Any]], None]

_recorder: ContextVar[UsageRecorder | None] = ContextVar(
    "call_usage_recorder", default=None
)


def set_call_recorder(recorder: UsageRecorder) -> Any:
    """注入当前上下文的用量记录器，返回 reset token。"""
    return _recorder.set(recorder)


def reset_call_recorder(token: Any) -> None:
    _recorder.reset(token)


def record_call(**payload: Any) -> None:
    recorder = _recorder.get()
    if recorder is not None:
        recorder(payload)
