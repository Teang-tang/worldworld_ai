# WorldWorld AI

<p align="center">
  <img src="assets/worldworld_ai-logo.png" alt="WorldWorld AI logo" width="520">
</p>

WorldWorld AI 是一个古风武侠主题的开放世界多 Agent 角色扮演 / 叙事游戏系统。
WorldWorld AI is a wuxia-themed open-world multi-agent roleplay / narrative game system.

玩家和角色共同生活在「沧澜」这片会持续变化的江湖里。你可以自由行动、主动寻人、离开当前场景、跳过时间、改变关系走向；角色会根据自己的性格、目标和已经经历过的事情作出回应。
Players and characters inhabit the same living jianghu (martial-arts world) called Canglan, which changes over time. You act freely — seek people out, leave scenes, skip time, and shift relationships. Characters respond based on their own personalities, goals, and everything that has happened to them so far.

最核心的目标是：**每次游玩都生成一条不一样的故事线**。即使是同一个角色，也会因为遇到的玩家不同、经历的事件不同、被对待的方式不同，慢慢展现出不一样的面貌。
The core goal is: **every playthrough generates a different story**. Even the same character will gradually reveal a different side of themselves depending on who they meet and how they are treated.

## 世界观 / World

- **沧澜江**：贯穿世界的大江，南北水路命脉，也是消息与传闻的载体。
- **临江城**：江边枢纽大城，镖局、商号、医馆、客栈云集，传闻传得最快也最容易走样。
- **云隐谷 / 云隐剑派**：正道山门，门规森严，重情义也重声名。
- **青冥山 / 忘川宫**：北境魔教总坛，与正道素有旧怨。

开局三位女主 / Three starting heroines：

- **沈清梧**（shenqingwu）：云隐剑派大师姐，清冷克制，把门派声名看得比命重。
- **苏映雪**（suyingxue）：忘川宫圣女，媚而不俗、亦正亦邪，身世与正道有旧怨。
- **温晚**（wenwan）：临江城温氏医馆医女，温婉通透，是刀光剑影之外的一方安宁。

## 项目特点 / Features

- **开放世界式推进**：不沿固定剧情树，系统接住你的行动并把故事推进到新场景。
- **自主生成角色**：剧情需要新角色时系统自动孵化，并赋予姓名、身份、目标、说话方式与记忆。
- **经历会改变角色**：一次冲突、一句被记住的话、一次失约，都会进入角色之后的判断。
- **角色有独立视角**：角色知道什么取决于他是否在场、是否收到书信、是否被人告知——信息差会自然制造误会与秘密。
- **关系网络自己长出来**：主要角色之间会形成印象、比较、信任、嫉妒、合作或回避。

## 如何使用 / How to Use

安装依赖 / Install dependencies:

```bash
uv sync
cp .env.example .env   # 填入 LLM_API_KEY / LLM_MODEL_ID 等
```

启动 / Start:

- Windows：双击根目录的 `start.bat`，启动后会自动打开浏览器。
- 命令行 / CLI：

```bash
uv run python -m uvicorn server:app --port 8000
```

（用 `python -m uvicorn` 而不是 `uv run uvicorn`，可避开 uv 在含非 ASCII 字符的路径下 `uvicorn.exe` 启动失败的问题。）

然后打开 / Then open: `http://localhost:8000`

## 玩法 / Gameplay

- 直接输入台词或行动（括号表示动作），与角色对话。
- 输入 `（去找沈清梧）`、`（等到晚上，给苏映雪送信）` 等改变场景或跳过时间。
- 每轮后台会生成几个可选行动；角色创建后出现「旁观」开关。
- 存档是不可变世界线节点，可从任意历史节点分叉。

## 技术栈 / Tech Stack

FastAPI + SSE · pydantic-ai（结构化输出）· Pydantic · sqlite-vec + aiosqlite · 文件系统即数据库（soul.md / status.md / memory.jsonl）· uv
