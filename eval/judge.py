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


def _build_judge_agent() -> Agent[None, RoleplayJudgement]:
    if not JUDGE_API_KEY:
        raise RuntimeError("EVAL_JUDGE_API_KEY / LLM_API_KEY 未配置，无法调用 judge")

    provider = JUDGE_PROVIDER.lower()
    if provider == "deepseek":
        model = OpenAIChatModel(
            JUDGE_MODEL_ID,
            provider=DeepSeekProvider(api_key=JUDGE_API_KEY),
        )
    elif provider == "anthropic":
        model = AnthropicModel(
            JUDGE_MODEL_ID,
            provider=AnthropicProvider(api_key=JUDGE_API_KEY),
        )
    elif provider == "openai":
        model = OpenAIChatModel(
            JUDGE_MODEL_ID,
            provider=OpenAIProvider(
                base_url=JUDGE_API_URL or None,
                api_key=JUDGE_API_KEY,
            ),
        )
    else:
        raise ValueError(
            f"Unsupported EVAL_JUDGE_PROVIDER: {JUDGE_PROVIDER!r}; "
            "supported: deepseek / anthropic / openai"
        )

    return Agent(
        model,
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
