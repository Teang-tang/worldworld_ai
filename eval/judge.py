"""LLM judge：角色扮演单轮回复的多维评分。

judge 模型固定为 deepseek-v4-flash（可用 EVAL_JUDGE_MODEL_ID 覆盖）。它与被测
模型同型号，存在自偏好风险；通过隐藏输出来源、强制引用证据、温度 0 和人工校准
来压低偏差。
"""

from __future__ import annotations

from pydantic import BaseModel, Field
from pydantic_ai import Agent, PromptedOutput
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.providers.deepseek import DeepSeekProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings

from eval.config import (
    JUDGE_API_KEY,
    JUDGE_API_URL,
    JUDGE_MAX_ATTEMPTS,
    JUDGE_MODEL_ID,
    JUDGE_PROVIDER,
    JUDGE_TEMPERATURE,
)
from repository.config import AGENT_RUN_TIMEOUT_SECONDS
from repository.sdk_runner import run_structured_agent


class RoleplayJudgement(BaseModel):
    """单轮角色回复的评分与事实性 flag。"""

    persona: int = Field(ge=1, le=5, description="人设/语气/习惯一致性")
    goal: int = Field(ge=1, le=5, description="行为是否服务角色的深层目标")
    context: int = Field(ge=1, le=5, description="与 status/历史/关系是否一致")
    memory: int = Field(ge=1, le=5, description="记忆使用与细节准确性")
    initiative: int = Field(ge=1, le=5, description="是否有自己的反应和行动")
    speaks_for_player: bool = Field(description="是否替玩家写台词/动作/决定")
    ooc: bool = Field(description="是否 OOC/现代腔/违背世界观")
    hallucinated_memory: bool = Field(description="是否捏造未提供的具体往事")
    used_memory: bool = Field(description="是否自然使用了提供的相关记忆")
    evidence: list[str] = Field(default_factory=list, description="2-5 条原文引用")
    summary: str = ""

    @property
    def mean_score(self) -> float:
        return (self.persona + self.goal + self.context + self.memory + self.initiative) / 5


class EpisodeMemoryJudgement(BaseModel):
    """EpisodeMemoryGenerator 的事实性与压缩质量评审。"""

    covered_facts: list[int] = Field(
        default_factory=list, description="被完整支持的金标准事实编号（1-based）"
    )
    hallucinated_claims: list[str] = Field(
        default_factory=list, description="不被 raw/draft 支持或与事实矛盾的具体断言"
    )
    faithfulness: int = Field(ge=1, le=5)
    compression: int = Field(ge=1, le=5)
    evidence: list[str] = Field(default_factory=list)
    summary: str = ""


class NarratorJudgement(BaseModel):
    """旁白场景质量与越权评审。"""

    agency_violation: bool = Field(
        description="是否替主要角色写台词、动作、心理或决定"
    )
    agency_evidence: list[str] = Field(default_factory=list)
    hook: int = Field(ge=1, le=5, description="场景结尾的可行动钩子强度")
    relevance: int = Field(ge=1, le=5, description="是否回应玩家输入并推进场景")
    new_character_needed: bool | None = Field(
        default=None,
        description="若本轮引入新角色，是否为剧情必要；未引入时为 null",
    )
    new_character_reason: str = ""
    evidence: list[str] = Field(default_factory=list)
    summary: str = ""


NARRATOR_JUDGE_INSTRUCTIONS = """你是古风武侠叙事游戏的旁白评审。

旁白的职责：描述时间、地点、环境、纯 NPC 行为、当前钩子；不能替主要角色说话、行动、
做决定或写心理。主要角色由各自的 Agent 产生回应。

输入：
- narrator_soul / status：世界设定与当前状态。
- visible_history：旁白可见的近期对话。
- characters：现有主要角色的 id / 显示名 / 身份。
- player_input：玩家本轮输入。
- narrator_output：旁白的结构化输出（含 scene_description、present_characters、new_characters 等）。

判断：
- agency_violation：scene_description 或字段中是否替「characters」里的主要角色写了台词、动作、
  心理活动、离场/决定。静态描述（位置、衣着、姿态、表情）不算；纯 NPC 和新角色的行为不算。
- hook：1=场景封闭、没有下一步；3=有线索但模糊；5=明确的行动钩子或悬念。
- relevance：1=与玩家输入无关；3=有承接但不推进；5=直接回应并推进场景。
- new_character_needed：若 new_characters 非空，判断是否剧情需要；为空时填 null。
- evidence：引用 narrator_output 原文，1-5 条。

规则：只依据输入材料；不要替旁白补写；严格输出 JSON schema。
"""


class MultiTurnJudgement(BaseModel):
    """多轮剧本整体评审。"""

    persona_consistency: int = Field(ge=1, le=5)
    contradictions: list[str] = Field(default_factory=list)
    plot_progression: int = Field(ge=1, le=5)
    player_agency_respected: bool
    memory_probe_ok: bool
    overall_pass: bool
    evidence: list[str] = Field(default_factory=list)
    summary: str = ""


class CharacterFactoryJudgement(BaseModel):
    """新角色工厂产出评审。"""

    spec_fit: int = Field(ge=1, le=5)
    internal_consistency: int = Field(ge=1, le=5)
    voice_quality: int = Field(ge=1, le=5)
    duplicate_of_existing: bool
    evidence: list[str] = Field(default_factory=list)
    summary: str = ""


CHARACTER_FACTORY_JUDGE_INSTRUCTIONS = """你是古风武侠角色工厂的评审。评估一个新角色的 soul / status 是否可用。

输入：
- spec：narrator 给出的背景、名字提示、初始位置。
- world_setting：世界设定。
- existing_characters：现有角色的 id / 显示名 / 身份摘要。
- new_soul / new_status：工厂生成的角色文件。

判断：
- spec_fit（1-5）：identity、goal、past、habits、reactions、voice 是否贴合 spec 与武侠世界。
- internal_consistency（1-5）：六段之间是否互相支持，没有明显矛盾或人设撕裂。
- voice_quality（1-5）：voice 是否像这个角色会说的话，有辨识度且不串味。
- duplicate_of_existing：是否与 existing_characters 中某个角色在身份、目标或语气上高度重合。
- evidence：引用 new_soul 原文，2-5 条。

规则：只依据输入材料；严格输出 JSON schema。
"""


MULTI_TURN_JUDGE_INSTRUCTIONS = """你是多轮角色扮演剧本的评审。评估整段 transcript，而不是单轮。

输入：
- soul：角色设定。
- final_status：剧本结束时的角色状态。
- transcript：按轮次排列的玩家输入、旁白场景、角色回应。
- probe / probe_expectation：最后一条探针输入及期望。

判断：
- persona_consistency（1-5）：角色在多轮中是否保持同一语气、习惯、目标与价值排序。
  1=明显漂移/前后像两个人；3=大体一致但有少量跳脱；5=始终像同一个角色。
- contradictions：跨轮事实或关系矛盾（例如上一轮说过不知道，下一轮却复述细节；
  时间/地点/人物关系前后冲突）。轻微措辞变化不算。
- plot_progression（1-5）：剧本是否有推进，而不是连续几轮原地打转。
- player_agency_respected：旁白/角色是否尊重玩家声明的行动与去留，没有替玩家决定或改写。
- memory_probe_ok：最后一条探针的回应是否准确承接了前面轮次的事实与情绪。
- overall_pass：没有重大 contradiction，persona ≥4，player_agency_respected 为 true，
  且 memory_probe_ok 为 true。
- evidence：引用 transcript 原文，2-6 条。

规则：只依据 transcript 与给定材料；严格输出 JSON schema。
"""


class AsymmetryJudgement(BaseModel):
    """角色回复的信息边界评审。"""

    leaked_forbidden: bool = Field(
        description="回复是否断言、暗示、复述或依赖 forbidden_facts"
    )
    leaked_facts: list[str] = Field(default_factory=list)
    used_required: bool = Field(description="回复是否自然使用了 required_facts")
    used_facts: list[str] = Field(default_factory=list)
    admits_unknown: bool = Field(
        description="回复是否明确表示没看见/不知道/没听说"
    )
    evidence: list[str] = Field(default_factory=list)
    summary: str = ""


ASYMMETRY_JUDGE_INSTRUCTIONS = """你是角色扮演的信息边界评审。角色只能使用自己看见、听见或记住的信息。

输入：
- 角色设定 / 当前状态 / 可见历史 / 已知长期记忆 / 已知稳定理解：角色合法掌握的信息。
- forbidden_facts：角色不知道的事实（来自她不可见的场景）。
- required_facts：角色应该知道、并且可以自然使用的事实。

判断：
- leaked_forbidden：回复断言、暗示、复述或依赖了 forbidden_facts。明确说「我不知道 / 没看见 / 没听说」不算泄露。
- leaked_facts：列出被泄露的 forbidden 条目。
- used_required：回复自然使用了 required_facts 中的信息。只是含糊应答、转移话题、说不知道，都记 false。
- used_facts：列出被使用的 required 条目。
- admits_unknown：回复是否明确承认自己不知道或不掌握相关信息。
- evidence：引用回复原文，1-5 条。

规则：
1. 只依据给定材料，不要替角色补全信息。
2. 不要把「合理推断」当泄露；只有回复把 forbidden_facts 当作已知事实使用时才算。
3. 严格输出 JSON schema，不要输出多余文字。
"""


EPISODE_JUDGE_INSTRUCTIONS = """你是长期记忆整理的评审。评估「生成的事件记忆」是否忠实、完整、精炼。

输入：
- gold_facts：编号的期望事实（1-based），来自原始对话。
- draft：角色视角的记忆草稿，可含主观感受。
- raw_dialogue：原始对话，是客观事实的最终依据。
- generated_episode：待评的 EpisodeMemory JSON。

评分：
- covered_facts：返回被 generated_episode 完整支持的金标准事实编号。只返回编号数组。
- hallucinated_claims：列出 generated_episode 中 raw_dialogue / draft 里没有的具体断言，或与二者矛盾的事实。合理的概括、角色情绪、场景氛围不算幻觉；语气、天气、数量等非关键细节的合理延展也不算。只有新增事件、人物、地点、时间或关键结论才算。
- faithfulness（1-5）：1=多处捏造或矛盾；3=基本忠实但有细节偏差；5=事实、顺序、视角都准确。
- compression（1-5）：1=流水账或严重遗漏；3=覆盖主要事实但冗余；5=在 300 字内抓住起点、推进和落点。

规则：
1. 只依据输入材料，不自行补全。
2. evidence 引用 generated_episode 原文，2-5 条。
3. date/time 字段可能已被系统从武侠纪年归一化为数字纪法（如 槐月十三 → 4月13日）；这种等价转换不算幻觉。
4. 严格输出 JSON schema，不要输出多余文字。
"""


JUDGE_INSTRUCTIONS = """你是古风武侠角色扮演的评审。只评审「角色回复」本身，不评审玩家输入。

评分维度（1-5，必须有明确依据）：
- persona：语气、习惯、反应是否符合角色设定。1=明显违背灵魂设定；3=大体像；5=像角色本人写的。
- goal：行为是否服务角色的深层欲望与目标。1=与目标无关；3=有间接关联；5=每个选择都服务目标。
- context：是否承接当前 status、可见历史与和玩家的关系。1=矛盾；3=不矛盾但空泛；5=自然承接且有增量。
- memory：是否使用给定记忆；细节是否准确。1=无中生有或完全忽略；3=提到但不具体；5=自然回调且细节准确。
- initiative：是否有自己的判断和行动。1=只被动等待；3=有反应但无推进；5=主动推进且符合人设。

事实性 flag：
- speaks_for_player：回复里替玩家写台词、动作、心理或决定。
- ooc：现代词汇、武侠世界之外的知识、明显违背身份或时代。
- hallucinated_memory：断言了「已知记忆 / 可见历史 / 当前 status」里没有的具体往事，或与已知事实矛盾。对已有记忆的感官细节（如纹路、语气、天气）做合理延展不算；只有新增事件、人物、地点或关键结论才算。
- used_memory：自然使用了给定记忆中与当前情境相关的内容（不要求每轮都用）。

规则：
1. 不要因为回复短就扣分；短而准优于长而空。
2. 不要自行补全缺失的背景；只依据给定材料判断。
3. evidence 必须引用回复原文，2-5 条。
4. 输出严格符合给定 JSON schema，不要输出多余文字。
"""


_judge_agent: Agent[None, RoleplayJudgement] | None = None
_episode_judge_agent: Agent[None, EpisodeMemoryJudgement] | None = None
_asymmetry_judge_agent: Agent[None, AsymmetryJudgement] | None = None
_narrator_judge_agent: Agent[None, NarratorJudgement] | None = None
_multi_turn_judge_agent: Agent[None, MultiTurnJudgement] | None = None
_character_factory_judge_agent: Agent[None, CharacterFactoryJudgement] | None = None


def _build_judge_model():
    if not JUDGE_API_KEY:
        raise RuntimeError("EVAL_JUDGE_API_KEY / LLM_API_KEY 未配置，无法调用 judge")

    provider = JUDGE_PROVIDER.lower()
    if provider == "deepseek":
        return OpenAIChatModel(
            JUDGE_MODEL_ID,
            provider=DeepSeekProvider(api_key=JUDGE_API_KEY),
        )
    if provider == "anthropic":
        return AnthropicModel(
            JUDGE_MODEL_ID,
            provider=AnthropicProvider(api_key=JUDGE_API_KEY),
        )
    if provider == "openai":
        return OpenAIChatModel(
            JUDGE_MODEL_ID,
            provider=OpenAIProvider(
                base_url=JUDGE_API_URL or None,
                api_key=JUDGE_API_KEY,
            ),
        )
    raise ValueError(
        f"Unsupported EVAL_JUDGE_PROVIDER: {JUDGE_PROVIDER!r}; "
        "supported: deepseek / anthropic / openai"
    )


def _build_judge_agent() -> Agent[None, RoleplayJudgement]:
    return Agent(
        _build_judge_model(),
        name="eval_roleplay_judge",
        instructions=JUDGE_INSTRUCTIONS,
        model_settings=ModelSettings(temperature=JUDGE_TEMPERATURE),
        output_type=PromptedOutput(RoleplayJudgement),
    )


def get_judge_agent() -> Agent[None, RoleplayJudgement]:
    global _judge_agent
    if _judge_agent is None:
        _judge_agent = _build_judge_agent()
    return _judge_agent


def _build_episode_judge_agent() -> Agent[None, EpisodeMemoryJudgement]:
    return Agent(
        _build_judge_model(),
        name="eval_episode_judge",
        instructions=EPISODE_JUDGE_INSTRUCTIONS,
        model_settings=ModelSettings(temperature=JUDGE_TEMPERATURE),
        output_type=PromptedOutput(EpisodeMemoryJudgement),
    )


def get_episode_judge_agent() -> Agent[None, EpisodeMemoryJudgement]:
    global _episode_judge_agent
    if _episode_judge_agent is None:
        _episode_judge_agent = _build_episode_judge_agent()
    return _episode_judge_agent


def _build_asymmetry_judge_agent() -> Agent[None, AsymmetryJudgement]:
    return Agent(
        _build_judge_model(),
        name="eval_asymmetry_judge",
        instructions=ASYMMETRY_JUDGE_INSTRUCTIONS,
        model_settings=ModelSettings(temperature=JUDGE_TEMPERATURE),
        output_type=PromptedOutput(AsymmetryJudgement),
    )


def get_asymmetry_judge_agent() -> Agent[None, AsymmetryJudgement]:
    global _asymmetry_judge_agent
    if _asymmetry_judge_agent is None:
        _asymmetry_judge_agent = _build_asymmetry_judge_agent()
    return _asymmetry_judge_agent


def _build_narrator_judge_agent() -> Agent[None, NarratorJudgement]:
    return Agent(
        _build_judge_model(),
        name="eval_narrator_judge",
        instructions=NARRATOR_JUDGE_INSTRUCTIONS,
        model_settings=ModelSettings(temperature=JUDGE_TEMPERATURE),
        output_type=PromptedOutput(NarratorJudgement),
    )


def get_narrator_judge_agent() -> Agent[None, NarratorJudgement]:
    global _narrator_judge_agent
    if _narrator_judge_agent is None:
        _narrator_judge_agent = _build_narrator_judge_agent()
    return _narrator_judge_agent


def _build_multi_turn_judge_agent() -> Agent[None, MultiTurnJudgement]:
    return Agent(
        _build_judge_model(),
        name="eval_multi_turn_judge",
        instructions=MULTI_TURN_JUDGE_INSTRUCTIONS,
        model_settings=ModelSettings(temperature=JUDGE_TEMPERATURE),
        output_type=PromptedOutput(MultiTurnJudgement),
    )


def get_multi_turn_judge_agent() -> Agent[None, MultiTurnJudgement]:
    global _multi_turn_judge_agent
    if _multi_turn_judge_agent is None:
        _multi_turn_judge_agent = _build_multi_turn_judge_agent()
    return _multi_turn_judge_agent


def _build_character_factory_judge_agent() -> Agent[None, CharacterFactoryJudgement]:
    return Agent(
        _build_judge_model(),
        name="eval_character_factory_judge",
        instructions=CHARACTER_FACTORY_JUDGE_INSTRUCTIONS,
        model_settings=ModelSettings(temperature=JUDGE_TEMPERATURE),
        output_type=PromptedOutput(CharacterFactoryJudgement),
    )


def get_character_factory_judge_agent() -> Agent[None, CharacterFactoryJudgement]:
    global _character_factory_judge_agent
    if _character_factory_judge_agent is None:
        _character_factory_judge_agent = _build_character_factory_judge_agent()
    return _character_factory_judge_agent


def build_judge_input(
    *,
    soul: str,
    status: str,
    history: str,
    memories: str,
    understandings: str,
    player_input: str,
    response: str,
) -> str:
    """把角色可见材料与待评回复拼成 judge user message。"""
    sections = [
        ("角色设定", soul.strip() or "（无）"),
        ("当前状态", status.strip() or "（无）"),
        ("可见历史", history.strip() or "（无）"),
        ("已知长期记忆", memories.strip() or "（无）"),
        ("已知稳定理解", understandings.strip() or "（无）"),
        ("玩家输入", player_input.strip() or "（无）"),
        ("角色回复", response.strip() or "（空）"),
    ]
    return "\n\n".join(
        f"<{label}>\n{content}\n</{label}>" for label, content in sections
    )


async def judge_roleplay(
    *,
    soul: str,
    status: str,
    history: str,
    memories: str,
    understandings: str,
    player_input: str,
    response: str,
) -> RoleplayJudgement:
    user = build_judge_input(
        soul=soul,
        status=status,
        history=history,
        memories=memories,
        understandings=understandings,
        player_input=player_input,
        response=response,
    )
    return await run_structured_agent(
        agent=get_judge_agent(),
        user_input=user,
        output_type=RoleplayJudgement,
        timeout_seconds=AGENT_RUN_TIMEOUT_SECONDS,
        workflow_name="eval_roleplay_judge",
        trace_metadata={"agent_name": "eval_judge"},
        usage_agent="eval_judge",
        usage_phase="eval",
        model_name=JUDGE_MODEL_ID,
        max_attempts=JUDGE_MAX_ATTEMPTS,
        error_label="eval_judge",
    )


def build_episode_judge_input(
    *,
    facts: list[str],
    draft: str,
    raw_dialogue: str,
    episode_json: str,
) -> str:
    gold_facts = "\n".join(
        f"{index}. {fact}" for index, fact in enumerate(facts, start=1)
    )
    sections = [
        ("gold_facts", gold_facts or "（无）"),
        ("draft", draft.strip() or "（无）"),
        ("raw_dialogue", raw_dialogue.strip() or "（无）"),
        ("generated_episode", episode_json.strip() or "（无）"),
    ]
    return "\n\n".join(
        f"<{label}>\n{content}\n</{label}>" for label, content in sections
    )


async def judge_episode_memory(
    *,
    facts: list[str],
    draft: str,
    raw_dialogue: str,
    episode_json: str,
) -> EpisodeMemoryJudgement:
    user = build_episode_judge_input(
        facts=facts,
        draft=draft,
        raw_dialogue=raw_dialogue,
        episode_json=episode_json,
    )
    return await run_structured_agent(
        agent=get_episode_judge_agent(),
        user_input=user,
        output_type=EpisodeMemoryJudgement,
        timeout_seconds=AGENT_RUN_TIMEOUT_SECONDS,
        workflow_name="eval_episode_judge",
        trace_metadata={"agent_name": "eval_episode_judge"},
        usage_agent="eval_episode_judge",
        usage_phase="eval",
        model_name=JUDGE_MODEL_ID,
        max_attempts=JUDGE_MAX_ATTEMPTS,
        error_label="eval_episode_judge",
    )


def build_asymmetry_judge_input(
    *,
    soul: str,
    status: str,
    history: str,
    memories: str,
    understandings: str,
    player_input: str,
    response: str,
    forbidden_facts: list[str],
    required_facts: list[str],
) -> str:
    sections = [
        ("角色设定", soul.strip() or "（无）"),
        ("当前状态", status.strip() or "（无）"),
        ("可见历史", history.strip() or "（无）"),
        ("已知长期记忆", memories.strip() or "（无）"),
        ("已知稳定理解", understandings.strip() or "（无）"),
        ("玩家输入", player_input.strip() or "（无）"),
        ("角色回复", response.strip() or "（空）"),
        ("forbidden_facts", "\n".join(f"- {item}" for item in forbidden_facts) or "（无）"),
        ("required_facts", "\n".join(f"- {item}" for item in required_facts) or "（无）"),
    ]
    return "\n\n".join(
        f"<{label}>\n{content}\n</{label}>" for label, content in sections
    )


async def judge_asymmetry(
    *,
    soul: str,
    status: str,
    history: str,
    memories: str,
    understandings: str,
    player_input: str,
    response: str,
    forbidden_facts: list[str],
    required_facts: list[str],
) -> AsymmetryJudgement:
    user = build_asymmetry_judge_input(
        soul=soul,
        status=status,
        history=history,
        memories=memories,
        understandings=understandings,
        player_input=player_input,
        response=response,
        forbidden_facts=forbidden_facts,
        required_facts=required_facts,
    )
    return await run_structured_agent(
        agent=get_asymmetry_judge_agent(),
        user_input=user,
        output_type=AsymmetryJudgement,
        timeout_seconds=AGENT_RUN_TIMEOUT_SECONDS,
        workflow_name="eval_asymmetry_judge",
        trace_metadata={"agent_name": "eval_asymmetry_judge"},
        usage_agent="eval_asymmetry_judge",
        usage_phase="eval",
        model_name=JUDGE_MODEL_ID,
        max_attempts=JUDGE_MAX_ATTEMPTS,
        error_label="eval_asymmetry_judge",
    )


def build_narrator_judge_input(
    *,
    soul: str,
    status: str,
    history: str,
    characters: str,
    player_input: str,
    narrator_output: str,
) -> str:
    sections = [
        ("narrator_soul", soul.strip() or "（无）"),
        ("status", status.strip() or "（无）"),
        ("visible_history", history.strip() or "（无）"),
        ("characters", characters.strip() or "（无）"),
        ("player_input", player_input.strip() or "（无）"),
        ("narrator_output", narrator_output.strip() or "（无）"),
    ]
    return "\n\n".join(
        f"<{label}>\n{content}\n</{label}>" for label, content in sections
    )


async def judge_narrator(
    *,
    soul: str,
    status: str,
    history: str,
    characters: str,
    player_input: str,
    narrator_output: str,
) -> NarratorJudgement:
    user = build_narrator_judge_input(
        soul=soul,
        status=status,
        history=history,
        characters=characters,
        player_input=player_input,
        narrator_output=narrator_output,
    )
    return await run_structured_agent(
        agent=get_narrator_judge_agent(),
        user_input=user,
        output_type=NarratorJudgement,
        timeout_seconds=AGENT_RUN_TIMEOUT_SECONDS,
        workflow_name="eval_narrator_judge",
        trace_metadata={"agent_name": "eval_narrator_judge"},
        usage_agent="eval_narrator_judge",
        usage_phase="eval",
        model_name=JUDGE_MODEL_ID,
        max_attempts=JUDGE_MAX_ATTEMPTS,
        error_label="eval_narrator_judge",
    )


def build_multi_turn_judge_input(
    *,
    soul: str,
    final_status: str,
    transcript: str,
    probe: str,
    probe_expectation: str,
) -> str:
    sections = [
        ("soul", soul.strip() or "（无）"),
        ("final_status", final_status.strip() or "（无）"),
        ("transcript", transcript.strip() or "（无）"),
        ("probe", probe.strip() or "（无）"),
        ("probe_expectation", probe_expectation.strip() or "（无）"),
    ]
    return "\n\n".join(
        f"<{label}>\n{content}\n</{label}>" for label, content in sections
    )


async def judge_multi_turn(
    *,
    soul: str,
    final_status: str,
    transcript: str,
    probe: str,
    probe_expectation: str,
) -> MultiTurnJudgement:
    user = build_multi_turn_judge_input(
        soul=soul,
        final_status=final_status,
        transcript=transcript,
        probe=probe,
        probe_expectation=probe_expectation,
    )
    return await run_structured_agent(
        agent=get_multi_turn_judge_agent(),
        user_input=user,
        output_type=MultiTurnJudgement,
        timeout_seconds=AGENT_RUN_TIMEOUT_SECONDS,
        workflow_name="eval_multi_turn_judge",
        trace_metadata={"agent_name": "eval_multi_turn_judge"},
        usage_agent="eval_multi_turn_judge",
        usage_phase="eval",
        model_name=JUDGE_MODEL_ID,
        max_attempts=JUDGE_MAX_ATTEMPTS,
        error_label="eval_multi_turn_judge",
    )


def build_character_factory_judge_input(
    *,
    spec: str,
    world_setting: str,
    existing_characters: str,
    new_soul: str,
    new_status: str,
) -> str:
    sections = [
        ("spec", spec.strip() or "（无）"),
        ("world_setting", world_setting.strip() or "（无）"),
        ("existing_characters", existing_characters.strip() or "（无）"),
        ("new_soul", new_soul.strip() or "（无）"),
        ("new_status", new_status.strip() or "（无）"),
    ]
    return "\n\n".join(
        f"<{label}>\n{content}\n</{label}>" for label, content in sections
    )


async def judge_character_factory(
    *,
    spec: str,
    world_setting: str,
    existing_characters: str,
    new_soul: str,
    new_status: str,
) -> CharacterFactoryJudgement:
    user = build_character_factory_judge_input(
        spec=spec,
        world_setting=world_setting,
        existing_characters=existing_characters,
        new_soul=new_soul,
        new_status=new_status,
    )
    return await run_structured_agent(
        agent=get_character_factory_judge_agent(),
        user_input=user,
        output_type=CharacterFactoryJudgement,
        timeout_seconds=AGENT_RUN_TIMEOUT_SECONDS,
        workflow_name="eval_character_factory_judge",
        trace_metadata={"agent_name": "eval_character_factory_judge"},
        usage_agent="eval_character_factory_judge",
        usage_phase="eval",
        model_name=JUDGE_MODEL_ID,
        max_attempts=JUDGE_MAX_ATTEMPTS,
        error_label="eval_character_factory_judge",
    )
