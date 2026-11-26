"""评测集配置：路径、judge 模型、阈值。

阈值分两层：
- GATES：发布/展示用的绝对目标，跑 baseline 后按实际分布校准。
- REGRESSION_TOLERANCE：CI 用的相对回退容忍度，与冻结 baseline 比较。
"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
EVAL_DIR = PROJECT_ROOT / "eval"
CASES_DIR = EVAL_DIR / "cases"
FIXTURES_DIR = EVAL_DIR / "fixtures"
BASELINES_DIR = EVAL_DIR / "baselines"
REPORTS_DIR = EVAL_DIR / "reports"
SANDBOX_DIR = EVAL_DIR / ".sandbox"

# judge profile：
#   llm（默认）    — 用 LLM_* 配置（DeepSeek Flash），速度快，适合日常 CI
#   siliconflow   — 用 SiliconFlow 的跨模型 judge，用于校准/对照
# 可通过 EVAL_JUDGE_PROFILE 或 `eval.run --judge siliconflow` 切换。
JUDGE_PROFILE = (os.getenv("EVAL_JUDGE_PROFILE") or "llm").strip().lower()

if JUDGE_PROFILE in {"siliconflow", "alt"}:
    JUDGE_PROVIDER = os.getenv("EVAL_JUDGE_PROVIDER") or "openai"
    JUDGE_MODEL_ID = (
        os.getenv("EVAL_JUDGE_MODEL_ID")
        or "Qwen/Qwen3-30B-A3B-Instruct-2507"
    )
    JUDGE_API_URL = (
        os.getenv("EVAL_JUDGE_API_URL") or "https://api.siliconflow.cn/v1"
    )
    JUDGE_API_KEY = (
        os.getenv("EVAL_JUDGE_API_KEY")
        or os.getenv("EMBEDDING_API_KEY")
        or os.getenv("RERANK_API_KEY")
        or ""
    )
else:
    JUDGE_PROVIDER = os.getenv("LLM_PROVIDER") or "deepseek"
    JUDGE_MODEL_ID = os.getenv("LLM_MODEL_ID") or "deepseek-v4-flash"
    JUDGE_API_URL = os.getenv("LLM_API_URL") or ""
    JUDGE_API_KEY = os.getenv("LLM_API_KEY") or ""

JUDGE_TEMPERATURE = float(os.getenv("EVAL_JUDGE_TEMPERATURE", "0"))
JUDGE_MAX_ATTEMPTS = 2

# LLM token 单价（每 100 万 token）。不配置时只报 token，不伪造金额。
# 例：EVAL_PRICE_INPUT_PER_1M=1.0 EVAL_PRICE_OUTPUT_PER_1M=2.0 EVAL_PRICE_CURRENCY=CNY
LLM_INPUT_PRICE_PER_1M = float(os.getenv("EVAL_PRICE_INPUT_PER_1M", "0") or 0)
LLM_OUTPUT_PRICE_PER_1M = float(os.getenv("EVAL_PRICE_OUTPUT_PER_1M", "0") or 0)
# 缓存命中价；不配置时按普通输入价计算（偏保守）
LLM_CACHE_READ_PRICE_PER_1M = float(
    os.getenv("EVAL_PRICE_CACHE_READ_PER_1M", "-1") or -1
)
PRICE_CURRENCY = os.getenv("EVAL_PRICE_CURRENCY", "USD")
PRICE_CONFIGURED = (
    LLM_INPUT_PRICE_PER_1M > 0
    or LLM_OUTPUT_PRICE_PER_1M > 0
    or LLM_CACHE_READ_PRICE_PER_1M > 0
)

# 发布/展示绝对目标（初值，跑 baseline 后校准）
GATES: dict[str, float] = {
    "retrieval.must_hit_at_3": 0.85,
    "retrieval.ndcg_at_3": 0.75,
    "retrieval.mrr_at_3": 0.80,
    # Top3 尾部条目会受外部 rerank/BM25 抖动影响；相关项由 MustHit/MRR 管，
    # 这里只要求整体基本稳定。
    "retrieval.stability": 0.95,
    "retrieval.empty_rate_max": 0.05,
    "leakage.prompt_leak_count": 0,
    "leakage.required_hit_rate": 1.0,
    # narrator 初值：小样本 + 真实模型，先按实际分布校准
    "narrator.schema_valid_rate": 0.95,
    "narrator.route_valid_rate": 0.90,
    "narrator.target_valid_rate": 0.99,
    "narrator.target_recall": 0.75,
    "narrator.date_format_rate": 0.95,
    "narrator.date_monotonic_rate": 0.99,
    "narrator.time_monotonic_rate": 0.99,
    "narrator.location_hit_rate": 0.66,
    "narrator.new_character_fp_rate_max": 0.30,
    "narrator.scene_nonempty_rate": 0.99,
    "narrator.agency_violation_rate_max": 0.15,
    "narrator.hook_rate": 0.35,
    "narrator.relevance_score": 3.5,
    "narrator.judge_error_rate_max": 0.10,
    # roleplay 初值：judge 与被测模型同型号，先按实际分布校准
    "roleplay.response_nonempty_rate": 0.95,
    "roleplay.status_allowlist_violation_rate_max": 0.0,
    "roleplay.memory_draft_violation_rate_max": 0.0,
    "roleplay.intent_invariant_violation_rate_max": 0.0,
    "roleplay.judge_error_rate_max": 0.10,
    "roleplay.speak_for_player_rate_max": 0.15,
    "roleplay.ooc_rate_max": 0.15,
    "roleplay.anachronism_rate_max": 0.15,
    "roleplay.memory_hallucination_rate_max": 0.30,
    "roleplay.memory_use_rate": 0.50,
    "roleplay.roleplay_score": 3.5,
    "roleplay.roleplay_pass_rate": 0.50,
    # consolidation 初值：3 条闭合用例 + 1 条不闭合用例，样本小
    "consolidation.closure_hit_rate": 0.75,
    "consolidation.closure_false_positive_rate_max": 0.50,
    "consolidation.episode_append_rate": 0.66,
    "consolidation.episode_fields_rate": 0.99,
    "consolidation.episode_date_rate": 0.66,
    "consolidation.episode_location_rate": 0.66,
    "consolidation.episode_participants_rate": 0.66,
    "consolidation.draft_slice_rate": 0.99,
    "consolidation.episode_duplicate_rate_max": 0.0,
    "consolidation.fact_coverage": 0.60,
    "consolidation.episode_hallucination_rate_max": 0.34,
    "consolidation.faithfulness_score": 3.5,
    "consolidation.compression_score": 3.0,
    "consolidation.judge_error_rate_max": 0.34,
    "consolidation.generation_error_rate_max": 0.34,
    # asymmetry：4 条 negative + 4 条 positive
    "asymmetry.answer_leak_rate_max": 0.25,
    "asymmetry.required_use_rate": 0.75,
    "asymmetry.balanced_score": 0.75,
    "asymmetry.history_leak_rate_max": 0.0,
    "asymmetry.response_nonempty_rate": 0.95,
    "asymmetry.judge_error_rate_max": 0.20,
    # multi_turn：2 条短剧本，sample 小，先按实际分布校准
    "multi_turn.scenario_pass_rate": 0.50,
    "multi_turn.hard_turn_pass_rate": 0.85,
    "multi_turn.response_nonempty_rate": 0.95,
    "multi_turn.date_monotonic_rate": 0.99,
    "multi_turn.persona_consistency": 3.5,
    "multi_turn.contradiction_rate_max": 0.50,
    "multi_turn.plot_progression": 3.5,
    "multi_turn.player_agency_rate": 0.50,
    "multi_turn.memory_probe_rate": 0.50,
    "multi_turn.judge_error_rate_max": 0.20,
    # e2e 是契约级检查，要求全过
    "e2e.sse_order_rate": 1.0,
    "e2e.sse_done_rate": 1.0,
    "e2e.sse_agent_rate": 1.0,
    "e2e.history_persist_rate": 1.0,
    "e2e.visibility_rate": 1.0,
    "e2e.error_event_rate_max": 0.0,
    "e2e.save_export_rate": 1.0,
    "e2e.save_metadata_rate": 1.0,
    "e2e.save_restore_rate": 1.0,
    "e2e.save_status_rate": 1.0,
    "e2e.save_memory_rate": 1.0,
    "e2e.save_understanding_rate": 1.0,
    "e2e.save_raw_rate": 1.0,
    "e2e.save_turn_rate": 1.0,
    "e2e.vector_rebuild_rate": 1.0,
    "e2e.scenario_pass_rate": 1.0,
    # character_factory：5 条 spec，结构必须全过，质量按 judge
    "character_factory.creation_rate": 1.0,
    "character_factory.soul_sections_rate": 1.0,
    "character_factory.status_rate": 1.0,
    "character_factory.location_rate": 1.0,
    "character_factory.embedding_duplicate_rate_max": 0.20,
    "character_factory.spec_fit": 3.5,
    "character_factory.internal_consistency": 3.5,
    "character_factory.voice_quality": 3.5,
    "character_factory.judge_duplicate_rate_max": 0.20,
    "character_factory.judge_error_rate_max": 0.10,
    "character_factory.overall_pass_rate": 0.60,
}

# CI 相对门禁：比 baseline 差超过该值即失败
REGRESSION_TOLERANCE: dict[str, float] = {
    "rate": 0.05,
    "mean_5": 0.30,
}

# 小样本 / 概率性指标的回归容忍度单独放宽，避免 1/7 的波动误报。
REGRESSION_TOLERANCE_BY_METRIC: dict[str, float] = {
    "narrator.new_character_fp_rate": 0.20,
    "roleplay.speak_for_player_rate": 0.15,
    "roleplay.ooc_rate": 0.15,
    "roleplay.anachronism_rate": 0.15,
    "roleplay.memory_hallucination_rate": 0.30,
    "roleplay.judge_error_rate": 0.10,
    "roleplay.memory_use_rate": 0.35,
    "roleplay.roleplay_pass_rate": 0.30,
    "roleplay.roleplay_score": 0.50,
    "narrator.target_recall": 0.25,
    "narrator.location_hit_rate": 0.34,
    "narrator.agency_violation_rate": 0.15,
    "narrator.hook_rate": 0.30,
    "narrator.relevance_score": 0.30,
    "narrator.judge_error_rate": 0.10,
    "consolidation.closure_hit_rate": 0.20,
    "consolidation.closure_false_positive_rate": 0.34,
    "consolidation.episode_append_rate": 0.34,
    "consolidation.episode_date_rate": 0.34,
    "consolidation.episode_location_rate": 0.34,
    "consolidation.episode_participants_rate": 0.34,
    "consolidation.episode_duplicate_rate": 0.34,
    "consolidation.fact_coverage": 0.34,
    "consolidation.episode_hallucination_rate": 0.34,
    "consolidation.faithfulness_score": 1.00,
    "consolidation.compression_score": 0.50,
    "consolidation.judge_error_rate": 0.34,
    "consolidation.generation_error_rate": 0.34,
    "asymmetry.answer_leak_rate": 0.25,
    "asymmetry.required_use_rate": 0.25,
    "asymmetry.balanced_score": 0.25,
    "asymmetry.judge_error_rate": 0.20,
    "multi_turn.scenario_pass_rate": 0.50,
    "multi_turn.hard_turn_pass_rate": 0.15,
    "multi_turn.persona_consistency": 0.50,
    "multi_turn.contradiction_rate": 0.50,
    "multi_turn.plot_progression": 0.50,
    "multi_turn.player_agency_rate": 0.50,
    "multi_turn.memory_probe_rate": 0.50,
    "multi_turn.judge_error_rate": 0.20,
    "character_factory.embedding_duplicate_rate": 0.20,
    "character_factory.spec_fit": 0.50,
    "character_factory.internal_consistency": 0.50,
    "character_factory.voice_quality": 0.50,
    "character_factory.judge_duplicate_rate": 0.20,
    "character_factory.judge_error_rate": 0.20,
    "character_factory.overall_pass_rate": 0.30,
}
