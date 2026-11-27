# WorldWorld AI

A wuxia-themed open-world **multi-agent roleplay / narrative game system**. Players and characters co-inhabit *Canglan* (沧澜), a living jianghu where characters keep their own memories, goals, and points of view. They respond based on who they are and what they have lived through, rather than following a fixed plot tree.

The core goal: **every playthrough generates a different story.** Even the same character reveals a different side depending on who they meet, what happens to them, and how they are treated.

## Features

- **Open-ended progression** — no hard-coded branches; the system absorbs the player's actions and carries the story into new scenes.
- **On-the-fly character generation** — new characters are incubated by the system when the plot needs them, complete with name, identity, goal, voice, and memory.
- **Experience changes characters** — a conflict, a remembered line, a missed appointment all feed into later judgments.
- **Information asymmetry** — what a character knows depends on whether they were present, received a letter, or were told. Gaps naturally produce misunderstandings and secrets.
- **Independent long-term memory** — each character keeps their own `memory.jsonl` (episodic), `understanding.jsonl` (stable beliefs), and `status.md` (current state).
- **Self-growing relationship graph** — main characters form impressions, comparisons, trust, jealousy, alliances, and avoidance toward one another.
- **Immutable worldline saves** — saves are immutable nodes; the story can fork from any historical point.

## World & Characters

- **Canglan River** (沧澜江) — the artery of the world, carrying goods, news, and rumor.
- **Linjiang City** (临江城) — a riverside hub of escorts, merchants, clinics, and inns, where rumors travel fastest and distort easiest.
- **Yunyin Valley / Yunyin Sword Sect** (云隐谷 / 云隐剑派) — an orthodox sect, strict in rules, heavy on loyalty and reputation.
- **Qingming Mountain / Wangchuan Palace** (青冥山 / 忘川宫) — the demonic cult's northern stronghold, long at odds with the orthodox world.

Three starting characters:

| Character | Directory id | Role |
|---|---|---|
| Shen Qingwu | `shenqingwu` | eldest disciple of the Yunyin Sword Sect, cold and restrained, values the sect's reputation above her life |
| Su Yingxue | `suyingxue` | the Wangchuan Palace's holy maiden, seductive without vulgarity, morally ambiguous, with old grievances against the orthodox world |
| Wen Wan | `wenwan` | a physician at the Wen clinic in Linjiang City, gentle and perceptive, a pocket of peace beyond the sword-fighting world |

## Tech Stack

- **Python 3.11+**, managed with `uv`
- **FastAPI + SSE** — server-sent events over `/api/chat`
- **pydantic-ai** — `Agent` / `PromptedOutput` structured output
- **sqlite-vec + aiosqlite** — local vector memory retrieval (BM25 hybrid + rerank + time decay)
- **Filesystem-as-database** — `soul.md` / `status.md` / `memory.jsonl`, human-readable and editable
- **Alpine.js** frontend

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

## Gameplay

- Type dialogue or actions (actions in parentheses) to talk to characters.
- Use `(去找沈清梧)` / `(等到晚上，给苏映雪送信)` to change scenes or skip time.
- A few optional actions are generated in the background each round; an "observe" toggle appears once characters exist.
- Saves are immutable worldline nodes; fork from any historical node.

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

The direction is enforced statically by `tests/test_layer_dependencies.py` (AST-based); a new reverse import fails the corresponding case.

## Evaluation Suite

The project ships a full quality evaluation system (`eval/`), complementary to the contract tests (`tests/`): **tests guard against regressions, eval measures quality.**

### One-click eval

Double-click `test.bat`, or:

```bash
uv run python -m eval.run --suite all --strict
```

### Suites

| Suite | What it evaluates |
|---|---|
| `retrieval` | long-term memory retrieval (MustHit@3 / nDCG / MRR / stability / empty rate) |
| `narrator` | narrator structured output, valid routing, time monotonicity, agency violation, hooks |
| `roleplay` | single-turn roleplay (five-dimension judge + writeback invariants + memory hallucination) |
| `consolidation` | memory consolidation (closure boundaries, episode fact coverage, understanding links) |
| `asymmetry` | information asymmetry (prompt leak + answer-level leak + visible-fact usage) |
| `multi_turn` | multi-turn scenarios (persona consistency, cross-turn contradictions, player agency, memory probes) |
| `character_factory` | new-character incubation (six-section soul completeness, consistency, duplication) |
| `e2e` | SSE event ordering + save/load round-trip |
| `leakage` | prompt-level information leak (fully deterministic) |

Cost and latency are also tracked (tokens / cache / p50 / p95, broken down by suite, agent, and phase).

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
```

### Human calibration of the judge

```bash
uv run python -m eval.calibrate prepare   # generate a blind-review pack
# fill human_label in eval/calibration/v1/labels.csv
uv run python -m eval.calibrate score     # compute agreement / QWK / kappa
```

## Testing

```bash
uv run python -m pytest -q
```

Contract tests cover domain entities, date value objects, LLM DTO contracts, memory JSONL I/O, and layer-dependency enforcement. Vector-related tests depend on the embedding configuration in `.env`.

## Development Conventions

- Layered dependency direction is strictly inward (see above), enforced by static tests.
- All I/O uses `async/await`; parallel character invocations use `asyncio.gather()`.
- Bare `except:` is forbidden; catch specific exceptions and keep contextual logs.
- `LLM*` DTOs form an anti-corruption layer — they do not inherit from `models/` entities, and system fields are never exposed to the LLM.
- Chinese docstrings explain *why*, not the surface meaning of the code.

## License

TBD.
