# WorldWorld AI

一个古风武侠题材的开放世界多角色扮演 / 叙事游戏。你扮演一名初入江湖的人，与几位性格各异的角色共同生活在「沧澜」这片会持续变化的江湖里——他们记得你做过的事，会因你的选择改变态度，也会在你看不到的地方各自行动。

核心目标只有一句话：**每一次游玩，都是一条不一样的故事线。**

---

## 你能体验到什么

- **每个角色都是「活」的。** 他们有独立的记忆、目标、脾气和说话方式。沈清梧清冷克制、把门派声名看得比命重；苏映雪媚而不俗、亦正亦邪；温晚温婉通透、是刀光剑影之外的一方安宁。你面对的不是复读台词的 NPC，而是会在意、会记仇、会心软的人。

- **你的每个选择都会留下痕迹。** 一次失约、一句被记住的话、一次出手相救，都会进入角色之后的判断。你今天随口答应的事，可能成为几天后她追问你的理由。

- **角色只知道自己看到的。** 她不在场的事她不会知道，你背着她做的事她也不会知道——误会和秘密就这样自然长出来。想让她知道什么、瞒她什么，都由你决定。

- **关系会自己生长。** 主要角色之间会互相比较、猜忌、合作、回避。你对一个人的态度，可能影响另一个人对你的看法。

- **世界可以分叉。** 存档是「世界线」上的节点，你可以随时回到过去的某个节点，重新做一次选择，走出一条完全不同的路。

- **剧情需要的人会自己出现。** 故事推进到需要新角色时，系统会当场「孵化」出一个有名有姓、有身份有目标的人物，而不是用一个路人甲凑数。

---

## 世界与角色

- **沧澜江**：贯穿世界的大江，南北水路命脉，也是消息与传闻的载体。
- **临江城**：江边枢纽大城，镖局、商号、医馆、客栈云集，传闻传得最快也最容易走样。
- **云隐谷 / 云隐剑派**：正道山门，门规森严，重情义也重声名。
- **青冥山 / 忘川宫**：北境魔教总坛，与正道素有旧怨。

开局三位主要角色：

| 角色 | 身份 |
|---|---|
| **沈清梧** | 云隐剑派大师姐，剑术冠绝同辈，代师掌派中事务，清冷克制，把门派声名看得比命重 |
| **苏映雪** | 忘川宫圣女，媚而不俗、亦正亦邪，身世与正道有旧怨 |
| **温晚** | 临江城温氏医馆医女，温婉通透，是刀光剑影之外的一方安宁 |

---

## 怎么玩

- 直接输入台词，或括号里的动作，与角色对话。
- 输入 `（去找沈清梧）`、`（等到晚上，给苏映雪送信）` 来改变场景或跳过时间。
- 每轮后台会生成几个可选行动；角色创建后会出现「旁观」开关，让你只看她们自己推进故事。
- 存档是不可变的世界线节点，可从任意历史节点分叉。

---

# Developer Guide

## Tech Stack

- **Python 3.11+**, managed with `uv`
- **FastAPI + SSE** — server-sent events over `/api/chat`
- **pydantic-ai** — `Agent` / `PromptedOutput` for structured output
- **sqlite-vec + aiosqlite** — local vector memory retrieval (BM25 hybrid + rerank + time decay)
- **Filesystem-as-database** — `soul.md` / `status.md` / `memory.jsonl`, human-readable and editable
- **Alpine.js** frontend

## Project Structure

```text
worldworld_ai/
├── server.py                 # FastAPI/SSE entry point (delivery layer)
├── config.toml               # non-secret runtime parameters
├── models/                   # domain layer (innermost): entities + value objects + pure rules, zero I/O
├── repository/               # infrastructure layer: files / sqlite-vec / LLM clients / logging
│   └── llm/                  #   LLM config parsing / embedding / rerank clients
├── app/                      # use-case layer: orchestration + agent assembly + LLM* DTOs + post-processing
│   ├── consolidation/        #   background memory consolidation
│   └── memory/               #   retrieval pipeline + vector index rebuild
├── prompts/                  # prompt constants (runtime / consolidation / worldgen)
├── eval/                     # quality evaluation suite (see below)
├── scripts/                  # maintenance scripts
├── static/                   # Alpine.js + HTML/JS frontend
├── data/templates/           # story templates (wuxia)
├── tests/                    # pytest contract tests
├── start.bat                 # Windows one-click start
└── test.bat                  # Windows one-click eval
```

### Layered dependency direction

```text
models/        ← itself only             # innermost: entities + value objects + pure rules
repository/    ← models/                 # infrastructure: files / vectors / LLM clients / logging
app/           ← models/ + repository/   # use cases: orchestration + agent assembly + DTOs + post-processing
server.py      ← everything
```

The direction is enforced statically by `tests/test_layer_dependencies.py` (AST-based); a reverse import fails the corresponding case.

## Architecture Highlights

- **Information asymmetry** — every message carries a `visible_to` scope; characters only see history they were present for.
- **Independent memory** — each character maintains `memory.jsonl` (episodic), `understanding.jsonl` (stable beliefs), and `status.md` (current state).
- **Narrator-first** — a narrator agent routes and progresses the scene *before* target characters respond, and never speaks for them.
- **Dual-layer memory** — Markdown files stay human-readable; the vector store handles retrieval.
- **Background consolidation** — an episode-closure detector slices drafts, a generator condenses them into structured episodic memory, and an understanding patcher updates stable beliefs.

## Evaluation Suite

The project ships a full quality evaluation system (`eval/`), complementary to the contract tests (`tests/`): **tests guard against regressions, eval measures quality.** A `test.bat` one-click runner executes the suites and prints a pass/fail dashboard with gates, baselines, and regressions.

| Suite | What it evaluates |
|---|---|
| `retrieval` | long-term memory retrieval (MustHit@3 / nDCG / MRR / stability / empty rate) |
| `narrator` | structured output, valid routing, time monotonicity, agency violation, hooks |
| `roleplay` | single-turn roleplay (five-dimension judge + writeback invariants + memory hallucination) |
| `consolidation` | closure boundaries, episode fact coverage, understanding links |
| `asymmetry` | information asymmetry (prompt leak + answer-level leak + visible-fact usage) |
| `multi_turn` | multi-turn scenarios (persona consistency, cross-turn contradictions, player agency, memory probes) |
| `character_factory` | new-character incubation (six-section soul completeness, consistency, duplication) |
| `e2e` | SSE event ordering + save/load round-trip |
| `leakage` | prompt-level information leak (fully deterministic) |

Cost and latency are also tracked (tokens / cache / p50 / p95, broken down by suite, agent, and phase).

### Baseline snapshot

The values below are frozen baselines from `eval/baselines/*.json` (DeepSeek Flash judge); they drift with model/prompt changes and small sample sizes, so treat them as indicative rather than fixed.

| Suite | Key metric | Value |
|---|---|---|
| retrieval | MustHit@3 / nDCG@3 / MRR@3 | 0.944 / 0.802 / 0.944 |
| narrator | schema / route / target validity | 1.000 / 1.000 / 1.000 |
| narrator | agency violation / hook pass / relevance | 0.000 / 1.000 / 4.25 |
| roleplay | overall score (1–5) / pass rate | 4.69 / 1.000 |
| roleplay | speak-for-player / OOC / hallucination | 0.000 / 0.143 / 0.000 |
| consolidation | closure hit / fact coverage | 1.000 / 1.000 |
| asymmetry | answer leak / required-fact use | 0.000 / 1.000 |
| character_factory | spec fit / internal consistency / voice | 4.8 / 4.6 / 4.8 |
| multi_turn | scenario pass / persona consistency | 1.000 / 4.5 |
| e2e | SSE order / save-load restore | 1.000 / 1.000 |
| leakage | prompt leak count | 0 |

### Common commands

```bash
# a single suite
uv run python -m eval.run --suite narrator --strict

# cross-model judge (default DeepSeek; switch to SiliconFlow's Qwen for comparison)
uv run python -m eval.run --suite narrator --judge siliconflow

# accept this run as the baseline (CI then gates on relative regressions)
uv run python -m eval.run --suite all --write-baseline

# multi-turn scenarios (expensive; not run by `--suite all` by default)
uv run python -m eval.run --suite multi_turn

# human calibration of the judge
uv run python -m eval.calibrate prepare
# ... fill human_label in eval/calibration/v1/labels.csv ...
uv run python -m eval.calibrate score
```

## Testing

```bash
uv run python -m pytest -q
```

Contract tests cover domain entities, date value objects, LLM DTO contracts, memory JSONL I/O, and layer-dependency enforcement. Vector-related tests depend on the embedding configuration in `.env`.

### Latency benchmark

```bash
uv run python -m scripts.bench_latency --turns 20 --json-out eval/reports/latency_run.json
```

Consumes the SSE stream directly inside an isolated sandbox (no HTTP stack, no save-file pollution) and reports four end-to-end milestones: first byte (`narrator`), first character line, input unlocked (`response_done`), and full turn (`done`). The same run is also broken down per LLM call (narrator / state_updater / choices / each character), so slow stages can be attributed to a specific call instead of guessed.

### Latency-related runtime knobs

| `config.toml` key | Effect |
|---|---|
| `agent.parallel_turns` | Run same-round characters concurrently. Saves roughly one full agent round per extra target, at the cost of same-round characters not seeing each other until the next turn. |

## Quick Start

### Install

```bash
uv sync
cp .env.example .env   # fill in LLM_API_KEY / LLM_MODEL_ID, etc.
```

### Run

- **Windows one-click**: double-click `start.bat` (installs deps if needed, starts the server, opens the browser).
- Or from the CLI:

```bash
uv run python -m uvicorn server:app
```

Then open `http://localhost:8000`.

> On paths containing non-ASCII characters, `uv run uvicorn server:app` fails with
> `uv trampoline failed to canonicalize script path` on Windows, so always launch via
> `python -m uvicorn`. `start.bat` already handles this.

### Configuration

| File | Purpose |
|---|---|
| `.env` | secrets, model IDs, external service URLs (LLM / Embedding / Rerank / Eval judge) |
| `config.toml` | runtime strategy params (temperatures, retries, timeouts, retrieval weights, history watermark) |

Key `.env` entries:

```ini
LLM_PROVIDER=deepseek
LLM_MODEL_ID=deepseek-v4-flash
LLM_API_KEY=...
EMBEDDING_API_URL=https://api.siliconflow.cn/v1/embeddings
EMBEDDING_MODEL=BAAI/bge-m3
EMBEDDING_API_KEY=...
RERANK_MODEL=BAAI/bge-reranker-v2-m3
RERANK_API_KEY=...
```

`EMBEDDING_DIM=auto` omits the `dimensions` parameter; reranking is enabled only when `RERANK_MODEL` is set.

## Development Conventions

- Layered dependency direction is strictly inward, enforced by static tests.
- All I/O uses `async/await`; parallel character invocations use `asyncio.gather()`.
- Bare `except:` is forbidden; catch specific exceptions and keep contextual logs.
- `LLM*` DTOs form an anti-corruption layer — they never inherit from `models/` entities, and system fields are never exposed to the LLM.
- Chinese docstrings explain *why*, not the surface meaning of the code.

## License

MIT
