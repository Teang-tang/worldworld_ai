# AGENTS.md

古风武侠多 Agent 角色扮演 / 叙事游戏项目。当前实现基于 **FastAPI + pydantic-ai + Pydantic 结构化输出 + 文件记忆 + sqlite-vec**，使用 `uv` 作为项目管理器。

详细架构说明见 [CLAUDE.md](./CLAUDE.md)，此处只列开发时的关键约束。

## 分层依赖方向（必须遵守）

```
models/        ← (self only)            最内层领域层：实体 + 值对象 + 纯领域规则，零 I/O
repository/    ← models/                基础设施层：文件 / 向量 / LLM 客户端 / 日志；不得 import app/ 或 server
app/           ← models/ + repository/  用例层：编排 + agent 装配 + LLM* DTO + 后处理
server.py      ← all                    交付层
```

该方向由 `tests/test_layer_dependencies.py` 用 AST 静态强制，新增反向 import 会让测试失败。

## 关键设计约定

- **LLM* DTO 反腐层**：`app/llm_schema.py` 的 `LLM*` 契约与 `models/` 领域实体不互相继承，系统字段（id/memory_owner/raw_dialogue）绝不暴露给 LLM。
- **信息不对称**：每条消息带 `visible_to`，角色只看到自己可见的历史。
- **单一事实源**：对话历史只写 `narrator/raw/*.jsonl`；recall 状态运行时以 SQLite 为准；「和玩家的关系」prompt 构建时现算。
- **status.md 文件驱动白名单**：可写字段由文件现有 `## 标题` 决定；打算/待触发事件是 `intents.json`/`pending_events.json` 类型化列表。

## 代码规范

- Python 3.11+，完整类型注解，中文 docstring（解释"为什么"）。
- 所有 I/O 用 `async/await`；多角色并发用 `asyncio.gather()` / `asyncio.wait()`（`agent.parallel_turns = true` 时启用）。
- 禁止裸 `except:`，捕获具体异常并保留上下文日志。
- 一个函数做一件事，不为了抽象而抽象。

## 提交规范

```
<type>(<scope>): <中文描述> / <English description>
```

type 常见：`feat / refactor / fix / docs / chore / test / tune / perf / style`；scope 精确到模块。结尾附 `Co-Authored-By: Claude Code <noreply@anthropic.com>`。

## 世界观

- 世界「沧澜」：一江一城一山一谷——沧澜江、临江城、云隐谷（云隐剑派）、青冥山（忘川宫）。
- 开局三女主：沈清梧（shenqingwu，剑派大师姐）、苏映雪（suyingxue，魔教圣女）、温晚（wenwan，医馆医女）。
- 故事模板 `data/templates/wuxia/`；`narrator/soul.md` 是世界设定底盘。
