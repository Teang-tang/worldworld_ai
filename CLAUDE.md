Multi-Agent Roleplay / Narrative Game Project（古风武侠主题）。当前实现基于 **FastAPI + pydantic-ai + Pydantic 结构化输出 + 文件记忆 + sqlite-vec**，使用 `uv` 作为项目管理器。

## Core Design

- **Independent Memory**: Characters maintain their own `memory.jsonl / status.md`; the `narrator` maintains `status.md` and raw history
- **Information Asymmetry**: Messages are scoped via `visible_to`; characters not present in a scene cannot see that round's content
- **Narrator-First**: The `narrator` handles routing and scene progression before sequentially invoking target characters
- **Structured Output**: All structured agents use `PromptedOutput`, not XML; the system reads typed fields directly and writes them back to files
- **Dual-Layer Memory**: Markdown files are human-readable and editable; the vector store handles retrieval

## Tech Stack

- Python 3.11+
- FastAPI + SSE (Server-Sent Events)
- pydantic-ai (`pydantic-ai`) — `Agent` / `PromptedOutput` / `OpenAIChatModel`
- sqlite-vec + aiosqlite
- asyncio

## Current Project Structure

```text
agent-cosplayer/
├── server.py                   # FastAPI/SSE entry (delivery layer)
├── config.toml                 # Non-secret runtime parameters
├── data/
│   ├── runtime/                # Runtime state (ignored by git)
│   │   ├── characters/         # Runtime character data
│   │   └── vectors.sqlite      # Vector store
│   ├── templates/              # Story templates (wuxia)
├── models/                     # Domain layer (innermost): entities + value objects + pure domain rules, zero I/O
│   ├── character.py            # Character entity + get_display_name / extract_identity (derive from soul)
│   ├── memory.py               # EpisodeMemory / Understanding / UnderstandingHistoryEntry
│   ├── dates.py                # Game date value object (parse_cn_date / canonical_cn_date / game_day_*)
│   └── status_fields.py        # status.md known field-name constants
├── repository/                 # Infrastructure layer: all outward I/O (files / sqlite-vec / LLM clients / logging)
│   ├── config.py               # App config: paths, runtime params, character_path, get_agent_names
│   ├── agent_files.py          # Basic per-agent file IO + JSON sidecar + backup
│   ├── status_file.py          # status.md section engine (prose fields) + extract_status_field
│   ├── intent_queue.py         # 打算/待触发事件 typed-list store (intents.json / pending_events.json)
│   ├── runtime_state.py        # Global narrator turn counter + player name
│   ├── memory_store.py         # memory/understanding/draft JSONL IO + normalize (memory text format)
│   ├── character_repo.py       # CharacterRepository: soul cache + load→entity + writeback policy
│   ├── narrator_repo.py        # NarratorRepository: status / world_schedule read-write
│   ├── history.py              # Narrator raw JSONL dialogue history read
│   ├── message_router.py       # Dialogue write / visibility filtering
│   ├── narrator_output.py      # message helpers (extract_narrator_output / raw_message_text / role_to_speaker)
│   ├── save_manager.py         # Save / load / reset / opening load
│   ├── vector_store.py         # sqlite-vec vector storage (write/delete + raw candidate retrieval)
│   ├── sdk_runner.py           # SDK Runner invocation (run_structured_agent / run_app_agent), Logfire trace
│   ├── llm/                    # config (LLM_* parsing) / embedding / rerank clients
│   └── log_config/             # Logfire + business logger configuration (routing_logger / log_file_updates)
├── app/                        # Use-case layer: single-round orchestration + agent assembly + LLM DTOs
│   ├── conversation_flow.py    # Single-round dialogue orchestration and UI adapter functions
│   ├── conversation_service.py # Single character turn: retrieve memory → prompt → SDK → writeback
│   ├── narrator_service.py     # Narrator routing + state_updater orchestration (unpacks LLM DTOs → repos)
│   ├── character_factory.py    # New character incubation
│   ├── prompt_builder.py       # user-message / history window; build_status_block + render_player_relations
│   ├── memory_query_builder.py # Character retrieval query construction (RetrievalQueries)
│   ├── responses.py            # LLM response post-processing (clean_response / strip_thinking / is_valid_response)
│   ├── agent_factory.py        # Agent creation, registry, SDK model config, build_system_prompt
│   ├── llm_schema.py           # LLM structured output contracts (all LLM* prefixed)
│   ├── consolidation/          # Background memory consolidation (flow + inputs)
│   └── memory/                 # Retrieval pipeline (retrieval) + vector index rebuild (indexer)
├── prompts/                    # Prompt constant modules grouped by lifecycle
│   ├── consolidation_prompts.py  # Background consolidation: EpisodeClosureDetector / EpisodeMemoryGenerator / understanding
│   ├── runtime_prompts.py        # Main dialogue: character / narrator / choices / state_updater
│   ├── worldgen_prompts.py       # Character incubation
│   └── opening_intro.txt         # Gameplay intro text (player-facing)
├── eval/                       # Quality evaluation (retrieval / information asymmetry), separate from tests/
├── scripts/                    # Maintenance scripts
├── static/                     # Alpine.js + HTML/JS frontend
├── tests/                      # pytest tests
├── README.md
├── AGENTS.md
├── CLAUDE.md
└── .env
```

### Layered Dependency Direction

```text
models/        ← (self only)            # innermost domain layer: entities + value objects + 纯领域规则
repository/    ← models/                # infra: files / vector / LLM clients / logging; must NOT import app/ or server
app/           ← models/ + repository/  # use cases: orchestration + agent assembly + LLM* DTOs + response post-processing
server.py      ← all
```

无独立 `shared/`——纯领域规则进 `models/`，config / status 格式解析 / 消息助手进 `repository/`，LLM 输出后处理进 `app/`。

依赖方向由 `tests/test_layer_dependencies.py` 用 AST 静态强制（新增反向 import 会让对应用例失败）：models 不依赖任何外层；repository 不反依赖 app/server；app 不依赖 server。LLM 调用收敛在 `repository/`（sdk_runner + llm/ 客户端），agent 装配与 LLM* DTO 在 `app/`，consolidation/memory 检索流水线是 `app/` 子包。

## Runtime File Responsibilities

### Character Files

- `soul.md`: Handwritten character definition, read-only; divided into six sections: `<identity>` / `<goal>` / `<past>` / `<habits>` / `<reactions>` / `<voice>`. The `<goal>` section describes the character's deepest inner desires (desires around 武功/门派/成就 + deep relational longing)
- `memory.jsonl`: Character long-term memory, one structured `EpisodeMemory` per line (`id / date / time / location / participants / keywords / importance / content / memory_owner / title / raw_dialogue / last_recalled_at`), append-only, characters only
- `memory_draft.jsonl`: On-disk buffer for each round's `output.memory` (characters only), each line is `{"turn": int, "text": str}`; after consolidation's `EpisodeClosureDetector` determines closure, slices are read by `until_turn` to produce structured `EpisodeMemory` appended to `memory.jsonl`
- `understanding.jsonl`: Stable understandings formed by the character, one structured `Understanding` per line (`id / memory_owner / subject / keywords / content / linked_episodes / history`); records durable beliefs or interaction patterns rather than single events
- `status.md`: Current status (prose fields only). Characters contain "心境 / 在意的事 / Relationship with Player"; narrator contains "场景 / 当前时间 / Character Locations / 叙事焦点 …". 打算 / 待触发事件 live in `intents.json` / `pending_events.json`

### History Files

- Current dialogue history is **only written** to `data/runtime/characters/narrator/raw/YYYY-MM-DD.jsonl`
- Each message carries `visible_to`
- When characters read context, they filter messages by visibility

### Other Runtime Files

- `data/runtime/characters/last_choices.json`: Latest set of player options, restored on load, cleared on reset
- `data/runtime/characters/.turn_counter.json`: Global narrator-turn counter
- `data/runtime/characters/narrator/world_schedule.json`: Narrator-owned world event calendar
- `data/runtime/characters/*/.history_window_state.json`: Per-agent dialogue history window sidecar
- `data/runtime/characters/*/.consolidation_state.json`: Character memory consolidation progress sidecar

## Message Routing

The `narrator` decides who participates in the current round.

```text
User Input → narrator → targets: ["existing character name", ...] (LLMNarratorOutput.targets; may be empty if only introducing new characters this round)
```

### Narrator Responsibilities

- Analyze player input, output `targets` of currently existing characters who can respond this round
- Determine whether the player still wishes to interact with characters: if so, continue the current scene; if parting, skipping time, or no longer interacting, steer toward pending events or create equivalent immediate tension
- Every round must ensure at least one major character can perceive and respond to the player
- Describe time, location, present characters, environment, pure NPC behavior, and current hooks
- Do not add future events; future events are maintained by `state_updater` from character "Intentions"
- When the plot requires introducing a new character with relationship anchors, list `LLMNewCharacterRequest` anchors via `LLMNarratorOutput.new_characters`; `app/character_factory.py` incubates the directory
- **Never speak for characters or decide their actions**

## Single-Round Dialogue Flow

```text
User Message
  ↓
Invoke narrator, get LLMNarratorOutput (targets + date + time + location + present_characters + scene_description + new_characters)
  ↓
Emit narrator SSE immediately (first-byte priority — offline progression / incubation are not prerequisites)
  ↓
Offline progression (only when narrator jumps game time) → proactivity agent writes pending events
  ↓
Incubate new_characters: character_factory generates character_id, writes soul/status/memory
  ↓
Write structured narrator output to single raw history (with visible_to)
     (the previous three steps run in a detached task shielded from the SSE disconnect;
      the next turn awaits it via `_settle_pending_preparation` before touching history,
      so a client abort after the first byte cannot skip persistence or interleave two turns)
  ↓
Invoke target Agents (default: sequential, each response written before the next can see it;
                     `agent.parallel_turns = true`: concurrent on a shared history snapshot,
                     so same-round characters cannot see each other until the next turn)
  ↓
After each Agent response: write back from LLMCharacterOutput typed fields, broadcast to history
  ↓
Launch three post-response lines together:
  1. choice generation → cancellable auxiliary task
  2. state_updater → update narrator/status.md
  3. detect_and_consolidate(current_turn) → determine episode closure and merge memories
  ↓
Emit response_done so the UI can re-enable free input while those lines continue
```

Observation mode uses the same SSE chat endpoint with `mode="observe"`.

## Agent Output and Writeback Mechanism

All structured agents use pydantic-ai's `PromptedOutput` structured output:

- `LLMCharacterOutput`: `content`, `memory`, `status`, `triggered`, `add_event`
- `LLMNarratorOutput`: `targets`, `date`, `time`, `location`, `present_characters`, `scene_description`, `new_characters`
- `LLMNewCharacterRequest` / `LLMNewCharacterProfile`: New character incubation
- `LLMEpisodeMemory`: Single long-term memory event
- `EpisodeClosureDetector` output: `dict[str, list[LLMEpisodeClosureBoundary]]`
- `LLMUnderstandingPatch`: add/update patch for stable `Understanding` records
- `LLMStateUpdate`: `status`, `triggered`, `add_event` (post-round narrator state maintenance)
- `LLMChoices`: `choices`

### Writeback Rules

- `output.memory` → append one record tagged with current narrator turn number to `memory_draft.jsonl`
- `output.status` → overwrite corresponding prose fields in `status.md`
- `output.triggered` → `intent_queue.remove`
- `output.add_event` → `intent_queue.add`

Where:
- `narrator` operates the `待触发事件` queue (`pending_events.json`)
- Other characters operate the `打算` queue (`intents.json`)

## Prompt Composition

### Character Agent

`system` message: `soul.md` + `prompts.runtime_prompts.CHARACTER` + allowlisted fields. `user` message assembled in order: recent visible history → `status.md` → `<relevant_memories>` → `<relevant_understandings>` → current player input.

### Narrator Agent

`system` message: `soul.md` + `prompts.runtime_prompts.NARRATOR`. `user` message: recent history → `<fields>` → `status.md` → current player input. Narrator uses the main LLM config (`LLM_*`).

## Long-Term Memory Retrieval

- Vector store indexes EpisodeMemory and Understanding in separate tables; owner scope fixed to current character
- Each turn retrieves both episode memories and stable understandings; `app/memory_query_builder.py` builds retrieval queries from the character's `在意的事` status field and current location
- `app/memory/retrieval.py` handles: embedding → vector + BM25 candidates → hybrid fusion → (optional) rerank → recency sort → recall state update
- Recall ranking: vector relevance and BM25 relevance fused first, rerank (optional) replaces relevance, then in-game time recency layered on top

## Memory Consolidation

`app/consolidation/flow.py` handles background consolidation:

- Triggered by `detect_and_consolidate(current_turn)` at the end of each round: scans characters with `memory_draft.jsonl`, calls `EpisodeClosureDetector` to determine closures, executes `consolidate_agent(name, until_turn=closed_at_turn)` in parallel
- `consolidate_agent` slices draft + raw dialogue by `until_turn`, hands to `EpisodeMemoryGenerator` to produce a single `EpisodeMemory`, appends to `memory.jsonl`, then patches `understanding.jsonl` and syncs vector index

`narrator` does not maintain `memory.jsonl`, nor does it participate in consolidation.

## Configuration Sources

### `.env`

Holds secrets, model IDs, and external service URLs. `EMBEDDING_DIM=auto` means the embedding client omits `dimensions`. Rerank only enabled when `RERANK_MODEL` is configured.

### `config.toml`

Holds runtime strategy parameters: temperatures, retries, timeouts, vector retrieval weights, history watermark.

## Save and Reset

Handled by `repository/save_manager.py`, exposed via FastAPI endpoints: `POST /api/save`, `GET /api/saves`, `DELETE /api/save/{filename}`, `DELETE /api/save-node/{filename}`, `POST /api/load`, `POST /api/reset`. Saves are immutable worldline zip nodes; `metadata.json` (with `parent_save_id`) is the only persisted branch-relationship source.

Current built-in story template:

- `wuxia`: `shenqingwu`（沈清梧）/ `suyingxue`（苏映雪）/ `wenwan`（温晚）/ `narrator`

## Development Conventions

### Code Design

- Keep DRY, but don't abstract for abstraction's sake
- Prioritize simple, explicit, good-enough-for-now implementations
- One function does one thing, keep complexity controlled
- Complete type annotations (Python 3.11+)

### Error Handling

- LLM / embedding / database calls must retain contextual logs
- Check paths and existence before file operations
- Prohibit bare `except:`, catch specific exceptions

### Concurrency and Async

- All I/O operations use `async/await`
- Multi-character invocations use `asyncio.gather()` for parallel execution
- Consider concurrency protection for shared resources (files, vector store, consolidation tasks)

### Readability

- Variable and function names should be self-explanatory
- Comments explain "why", not restate surface meaning of code
- Sync documentation and prompts when structure changes

## Logging and Observability

- When Logfire is configured, reports PydanticAI traces, token/cost, routing events, memory retrieval and consolidation events; silently skipped when not configured
- Routing and memory modules use standard logger as business event entry points

## Testing Conventions

- Keep pure logic as unit-testable functions
- Use `pytest`
- Current tests include: domain entities, date value object, LLM DTO contracts, memory JSONL IO, layer-dependency enforcement
- Tests involving vector retrieval/embedding may depend on embedding configuration in `.env`
