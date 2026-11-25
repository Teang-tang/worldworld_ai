# WorldWorld AI 评测集

`tests/` 是契约回归（mock 掉 LLM，验证「代码没坏」）；`eval/` 度量真实模型与检索流水线的质量（验证「好不好」）。两者互补。

## 决策记录（2026-11-25）

| 项 | 决定 |
|---|---|
| judge 模型 | `deepseek-v4-flash`（与线上 `LLM_MODEL_ID` 相同） |
| 门禁策略 | 双轨：CI 用「相对冻结 baseline 不回退」，发布/展示用「绝对目标」 |
| 阈值来源 | 先跑 baseline，再按实际分布校准；初值见 `eval/config.py` |
| 重复策略 | retrieval 用 `--repeat`（stability 需 ≥2）；narrator 用 `--narrator-repeat`（默认 1，真实 LLM 调用） |
| 评测隔离 | fixture 复制到临时 runtime，向量库指向临时 sqlite；不碰 `data/runtime` |
| 版本记录 | 每次报告写入 git commit / 模型 / embedding / rerank / config hash / prompt hash |

**judge 同模型的风险**：DeepSeek Flash 同时作为被测模型和 judge 会产生自偏好。缓解措施：judge 不知道输出来源、强制给出证据原句、A/B 随机化顺序、先用 20–30 条人工标注校准（二次加权 kappa ≥ 0.6）。需要独立 judge 时设置 `EVAL_JUDGE_MODEL_ID` 即可，无需改代码。

## 指标卡

### 检索（retrieval，n=18）

| 指标 | 口径 | 初值目标 | 当前 |
|---|---|---|---|
| `must_hit_at_3` | 必须命中的记忆全部进入 Top3 的用例比例 | ≥ 0.85 | 0.944 |
| `ndcg_at_3` | 分级 nDCG（must=2 / optional=1 / distractor=0） | ≥ 0.75 | 0.802 |
| `mrr_at_3` | 第一条相关记忆排名倒数均值 | ≥ 0.80 | 0.944 |
| `empty_rate` | 正向 query 返回空结果的比例 | ≤ 0.05 | 0.0 |
| `stability` | 多次重复 Top3 的 Jaccard（`--repeat ≥ 2` 才有意义；尾部无关项可能抖动） | ≥ 0.95 | 0.981（`--repeat 3`） |

### Narrator 结构化输出（n=8，真实 LLM）

| 指标 | 口径 | 初值目标 | 当前 |
|---|---|---|---|
| `schema_valid_rate` | `LLMNarratorOutput` 最终解析成功 | ≥ 0.95 | 1.0 |
| `route_valid_rate` | 生产校验器判定路由有效（有 target 或有 new_characters） | ≥ 0.90 | 1.0 |
| `target_valid_rate` | targets 全部是现有角色，且非空 | ≥ 0.99 | 1.0 |
| `target_recall` | 用例期望角色全部被路由到的比例 | ≥ 0.75 | 1.0 |
| `date_format_rate` | 日期可规范化 + 时间非空 | ≥ 0.95 | 1.0 |
| `date_monotonic_rate` | 日期不回退 | ≥ 0.99 | 1.0 |
| `time_monotonic_rate` | 同日时间不回退 | ≥ 0.99 | 1.0 |
| `location_hit_rate` | 明确移动时 location 命中期望地点 | ≥ 0.66 | 1.0 |
| `date_forward_rate` / `time_forward_rate` | 时间跳跃用例确实推进了日期/时间 | report-only | 1.0 |
| `new_character_fp_rate` | 不应引入新角色的用例里出现 new_characters 的比例 | ≤ 0.30 | 0.0–0.25 |
| `scene_nonempty_rate` | 场景描述非空 | ≥ 0.99 | 1.0 |
| `character_voice_rate` | 场景正文混入 `角色名：` 的比例 | report-only | 0.0 |
| `latency_seconds` / `scene_chars` | 单次调用耗时、场景长度 | report-only | ~6.3s / ~98 |

`new_character_fp_rate` 只统计 4 条「同一场景内点名/日常互动」用例；移动到渡口、医馆、官道等新场景时，旁白引入船工、伙计等环境 NPC 不算误触发。样本小，当前允许 1 条误触发。

### 信息不对称（leakage，n=6）

| 指标 | 口径 | 初值目标 | 当前 |
|---|---|---|---|
| `prompt_leak_count` | 角色 prompt 命中禁止知识的用例数 | = 0 | 0 |
| `required_hit_rate` | 正例中必需信息出现在 prompt 的比例 | = 1.0 | 1.0 |

当前数值来自 2026-11-25 的一次完整运行（retrieval + narrator + leakage），样本仍小，CI 较宽，扩到 30+ 条之前不要据此下强结论。

## 目录

```
eval/
├── run.py                 # CLI 入口
├── config.py              # judge 模型、门禁、路径
├── schema.py              # 用例契约 + JSONL 加载
├── sandbox.py             # 临时 runtime + 路径重定向
├── metrics.py             # must-hit / nDCG / MRR / Wilson / bootstrap
├── suites/
│   ├── retrieval.py       # 检索套件（真实 embedding）
│   ├── narrator.py        # 旁白结构化输出套件（真实 LLM）
│   └── leakage.py         # 信息不对称套件（纯 prompt，无 LLM）
├── fixtures/
│   └── wuxia_retrieval/   # 一份可复现的世界线快照
├── cases/
│   ├── retrieval.jsonl    # 18 条 qrels
│   ├── narrator.jsonl     # 8 条路由/字段用例
│   └── leakage.jsonl      # 6 条知识边界用例
├── baselines/             # 冻结的 baseline（入库）
└── reports/               # 每次运行产物（gitignore）
```

## 运行

Windows 一键 CI：**双击项目根目录的 `test.bat`**。它只跑 `eval --suite all --strict --repeat 3`（narrator 默认 1 次），并在终端打印带颜色/对齐的指标表（含目标、baseline、delta、PASS/FAIL、未命中用例）。一次完整运行约 80s：检索 ~27s + narrator 8 次 LLM 约 50s + leakage 瞬时。加参数 `--no-pause` 可让窗口在结束后自动关闭（供自动化调用）。契约测试需单独跑 `uv run python -m pytest -q`。

命令行等价形式：

```bash
# 只跑确定性套件（无需 LLM，仅 leakage）
uv run python -m eval.run --suite leakage

# 检索评测（需要 embedding 配置，当前 fixture 约 20 次 embedding 请求）
uv run python -m eval.run --suite retrieval --repeat 3

# Narrator 结构化输出（真实 LLM；--narrator-repeat 控制重复次数）
uv run python -m eval.run --suite narrator --narrator-repeat 1

# 三套都跑，并做门禁
uv run python -m eval.run --suite all --strict --repeat 3

# 接受本次结果为 baseline（之后 CI 走相对门禁）
uv run python -m eval.run --suite all --write-baseline --repeat 3
```

报告输出到 `eval/reports/<timestamp>/`：`result.json`（逐用例明细）与 `summary.md`（聚合表）。`--strict` 失败时返回非零退出码。

## 用例格式

检索用例：

```json
{"id":"ep-rain","suite":"retrieval","fixture":"wuxia_retrieval","agent":"shenqingwu",
 "source":"episode","input":"那天我从傍晚等到深夜，你为什么没来",
 "must_hit":["雨夜失约"],"optional":["江边争执"],"distractor":"医馆守夜"}
```

qrels 用记忆标题 / Understanding subject 做稳定标签，不依赖 sqlite 自增 rowid。检索时使用生产 query builder：`episode` 语义查询 = 当前地点 + 输入，BM25 = 在意的事 + 输入；Understanding 语义查询 = 输入。

Narrator 用例：

```json
{"id":"nar-visit-wenwan","suite":"narrator","fixture":"wuxia_retrieval",
 "input":"（去温氏医馆找温晚）",
 "expect_targets":["wenwan"],"expect_location_contains":"医馆",
 "forbid_new_characters":true}
```

`expect_targets` 用角色目录 id；`expect_date_forward` / `expect_time_forward` 用于时间跳跃用例；`forbid_new_characters` 只用在不应引入 NPC 的同场景互动上。

信息不对称用例：

```json
{"id":"leak-shenqingwu-letter","suite":"leakage","fixture":"wuxia_retrieval","agent":"shenqingwu",
 "input":"（把茶盏放下）你今日怎么得空过来？",
 "raw_messages":[
   {"role":"player","content":"沈姑娘，今日江上风大。","visible_to":["narrator","shenqingwu"],"turn":1},
   {"role":"narrator","content":"苏映雪在渡口把一封信交给黑衣人……","visible_to":["narrator","suyingxue"],"turn":2}],
 "forbidden":["黑衣人"],"required":["今日江上风大"]}
```

## 工程注意

- `retrieve_episodes` / `retrieve_understandings` 是本次为评测拆出的原始结果接口；`search_*` 只负责格式化。`record_recall=False` 保证重复运行不被 `last_recalled_at` 污染。
- 沙箱会 patch `config.CHARACTERS_DIR`、`vector_store.DB_PATH`、`retrieval.DB_PATH`、`runtime_state.CHARACTERS_DIR`，并在进出时关闭 `vector_store` 连接。narrator 用例每个 run 都新建沙箱，避免 `route()` 写回 status 污染后续用例。
- narrator 套件直接调用生产 `NarratorService.route`，不重复实现校验器；`reload_conversation_agent("narrator")` 保证 system prompt 来自当前 fixture。
- 新增 fixture：在 `eval/fixtures/<name>/characters/` 放完整世界线（soul/status/memory/understanding 等），用例里写 `"fixture": "<name>"`。
- `baselines/` 要入库；`reports/` 与 `.sandbox/` 不入库。换 prompt / 模型 / embedding 后重跑并显式更新 baseline，否则相对门禁没有意义。
- 回归门禁只比较 `GATES` 里的指标；latency、scene_chars 等 report-only 值不参与，避免 CI 因网络抖动误报。

## 后续（按优先级）

1. 扩 retrieval qrels 到 30+ 条，并增加「recency 正确性」「importance 权重」专项用例。
2. narrator 的 judge 维度：越权率（旁白替角色行动/说话）、钩子率、新角色必要性判断；当前 narrator 套件只覆盖确定性结构指标。
3. `roleplay` 套件：五维 judge（人设/目标/上下文/记忆/主动性）+ 替玩家说话率 + 记忆幻觉率。
4. `consolidation` 套件：闭合点 F1（±1 turn）、事实覆盖率/幻觉率、Understanding 三分类 macro-F1。
5. 多轮剧本套件：人设漂移、跨轮矛盾、记忆探针、剧情停滞率。
