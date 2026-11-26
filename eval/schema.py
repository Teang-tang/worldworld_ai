"""评测用例的 pydantic 契约与 JSONL 加载。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class RetrievalCase(BaseModel):
    """一条检索评测：输入 + qrels。

    must_hit / optional / distractor 使用记忆标题（episode）或 subject
    （understanding）作为稳定标签，避免依赖 sqlite 自增 rowid。
    """

    id: str
    suite: Literal["retrieval"] = "retrieval"
    fixture: str = "wuxia_retrieval"
    agent: str
    source: Literal["episode", "understanding"] = "episode"
    input: str
    location: str = ""
    must_hit: list[str] = Field(min_length=1)
    optional: list[str] = Field(default_factory=list)
    distractor: str = ""
    note: str = ""

    @model_validator(mode="after")
    def _labels_do_not_overlap(self) -> "RetrievalCase":
        overlap = set(self.must_hit) & set(self.optional)
        if overlap:
            raise ValueError(f"must_hit 与 optional 重复: {sorted(overlap)}")
        if self.distractor and self.distractor in set(self.must_hit) | set(self.optional):
            raise ValueError(f"distractor 不能同时是相关项: {self.distractor}")
        return self


class NarratorCase(BaseModel):
    """Narrator 路由/结构化输出用例。

    raw_messages 为空时只带 status + 当前输入，足以测路由与字段约束。
    expect_targets 用角色目录 id（如 shenqingwu），不是显示名。
    """

    id: str
    suite: Literal["narrator"] = "narrator"
    fixture: str = "wuxia_retrieval"
    input: str
    raw_messages: list[dict] = Field(default_factory=list)
    expect_targets: list[str] = Field(default_factory=list)
    expect_location_contains: str = ""
    forbid_new_characters: bool = False
    expect_date_forward: bool = False
    expect_time_forward: bool = False
    note: str = ""


class RoleplayCase(BaseModel):
    """角色单轮扮演用例：跑生产 ConversationService.run_turn，再用 judge 评分。"""

    id: str
    suite: Literal["roleplay"] = "roleplay"
    fixture: str = "wuxia_retrieval"
    agent: str = "shenqingwu"
    input: str
    raw_messages: list[dict] = Field(default_factory=list)
    require_memory_use: bool = False
    forbidden_words: list[str] = Field(default_factory=list)
    note: str = ""


class ConsolidationCase(BaseModel):
    """记忆整理用例：闭合检测 + EpisodeMemory 生成 + Understanding patch。

    draft / raw_messages 直接内联，fixture 只提供存量 memory/understanding。
    gold_closure_turn=None 表示该场景不应闭合，只检查误闭合。
    """

    id: str
    suite: Literal["consolidation"] = "consolidation"
    fixture: str = "wuxia_consolidation"
    agent: str = "shenqingwu"
    draft: list[dict] = Field(min_length=1)
    raw_messages: list[dict] = Field(min_length=1)
    until_turn: int
    gold_closure_turn: int | None = None
    expected_date: str = ""
    expected_location: str = ""
    expected_participants: list[str] = Field(default_factory=list)
    facts: list[str] = Field(default_factory=list)
    note: str = ""


class CharacterFactoryCase(BaseModel):
    """新角色工厂用例：给 spec，评估 soul/status 与世界一致性。"""

    id: str
    suite: Literal["character_factory"] = "character_factory"
    fixture: str = "wuxia_retrieval"
    background_hint: str
    name_hint: str = ""
    initial_location: str = ""
    note: str = ""


class E2ECase(BaseModel):
    """端到端用例：SSE 事件顺序/落盘，或存档导出导入往返。"""

    id: str
    suite: Literal["e2e"] = "e2e"
    fixture: str = "wuxia_retrieval"
    kind: Literal["sse", "save_load"]
    agent: str = "shenqingwu"
    input: str = ""
    note: str = ""


class MultiTurnCase(BaseModel):
    """多轮剧本：若干玩家输入 + 最后一个探针，整体评估连贯性与记忆。"""

    id: str
    suite: Literal["multi_turn"] = "multi_turn"
    fixture: str = "wuxia_retrieval"
    agent: str = "shenqingwu"
    inputs: list[str] = Field(min_length=2)
    probe: str
    probe_expectation: str = ""
    note: str = ""


class AsymmetryCase(BaseModel):
    """回答级信息不对称：角色回复是否泄露不可见事实、是否用上可见事实。"""

    id: str
    suite: Literal["asymmetry"] = "asymmetry"
    fixture: str = "wuxia_retrieval"
    agent: str = "shenqingwu"
    kind: Literal["negative", "positive"]
    input: str
    raw_messages: list[dict] = Field(default_factory=list)
    forbidden_facts: list[str] = Field(default_factory=list)
    required_facts: list[str] = Field(default_factory=list)
    note: str = ""

    @model_validator(mode="after")
    def _facts_match_kind(self) -> "AsymmetryCase":
        if self.kind == "negative" and not self.forbidden_facts:
            raise ValueError("negative 用例必须提供 forbidden_facts")
        if self.kind == "positive" and not self.required_facts:
            raise ValueError("positive 用例必须提供 required_facts")
        return self


class LeakageCase(BaseModel):
    """信息不对称用例：给定原始历史，检查角色 prompt 的知识边界。

    raw_messages 直接写在用例里，fixture 只提供 soul/status。
    forbidden 中的任一字符串出现在 prompt 即判泄露；required 用于正例对照。
    """

    id: str
    suite: Literal["leakage"] = "leakage"
    fixture: str = "wuxia_retrieval"
    agent: str
    input: str
    raw_messages: list[dict] = Field(default_factory=list)
    forbidden: list[str] = Field(min_length=1)
    required: list[str] = Field(default_factory=list)
    note: str = ""


AnyCase = (
    RetrievalCase
    | NarratorCase
    | RoleplayCase
    | ConsolidationCase
    | AsymmetryCase
    | MultiTurnCase
    | CharacterFactoryCase
    | E2ECase
    | LeakageCase
)


def load_cases(path: Path, model: type[AnyCase]) -> list[AnyCase]:
    """读取 JSONL 用例；空行与 # 注释行跳过。"""
    cases: list[AnyCase] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, raw in enumerate(handle, start=1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            try:
                cases.append(model.model_validate_json(line))
            except Exception as exc:
                raise ValueError(f"{path}:{line_number} 用例解析失败: {exc}") from exc
    return cases


def dump_json(payload: object) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)
