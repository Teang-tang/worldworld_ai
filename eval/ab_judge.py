"""跨模型 judge A/B 对照。

对已冻结的校准样本（samples.json 里的 candidate 固定），用 Qwen judge 重打一遍，
再与人工标签、DeepSeek judge 标签做三方对比。

范围：roleplay + narrator（6 个样本）。multi_turn 的 judge 输入包含「剧本结束后
的 status」这一运行时状态，无法从 frozen candidate 忠实还原，故不纳入对照。

用法：
    uv run python -m eval.ab_judge [--judge siliconflow]
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

# 必须在 import eval.config / eval.judge 之前：先解析 --judge 写环境变量，再加载 .env
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
for _index, _arg in enumerate(sys.argv):
    if _arg == "--judge" and _index + 1 < len(sys.argv):
        os.environ["EVAL_JUDGE_PROFILE"] = sys.argv[_index + 1]
load_dotenv(_PROJECT_ROOT / ".env")

from eval.calibration_metrics import binary_agreement, score_agreement  # noqa: E402
from eval.config import CASES_DIR, EVAL_DIR  # noqa: E402
from eval.judge import judge_narrator, judge_roleplay  # noqa: E402
from models.character import extract_identity, get_display_name  # noqa: E402

CALIBRATION_DIR = EVAL_DIR / "calibration" / "v1"

_SCORE_ITEMS = {
    "persona", "goal", "context", "memory", "initiative",
    "hook", "relevance",
}
_BINARY_ITEMS = {
    "speaks_for_player", "ooc", "hallucinated_memory", "agency_violation",
}


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _load_specs() -> dict[str, dict[str, Any]]:
    specs: dict[str, dict[str, Any]] = {}
    for filename in ("roleplay.jsonl", "narrator.jsonl"):
        specs.update({item["id"]: item for item in _read_jsonl(CASES_DIR / filename)})
    return specs


def _load_human() -> dict[tuple[str, str], Any]:
    labels_path = CALIBRATION_DIR / "labels.csv"
    human: dict[tuple[str, str], Any] = {}
    with labels_path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            value = (row.get("human_label") or "").strip()
            if not value:
                continue
            kind = row.get("kind", "")
            if kind == "score_1_5":
                human[(row["sample_id"], row["item"])] = int(value)
            else:
                human[(row["sample_id"], row["item"])] = value.lower() in {
                    "true", "1", "yes", "y",
                }
    return human


def _fixture_agent(fixture: str, agent: str) -> Path:
    return EVAL_DIR / "fixtures" / fixture / "characters" / agent


def _roleplay_inputs(case_spec: dict[str, Any], candidate: str) -> dict[str, Any]:
    agent = case_spec["agent"]
    base = _fixture_agent(case_spec["fixture"], agent)
    soul = (base / "soul.md").read_text(encoding="utf-8")
    status = (base / "status.md").read_text(encoding="utf-8")

    memories_lines = []
    for line in _read_jsonl(base / "memory.jsonl"):
        memories_lines.append(
            f"- [{line.get('date', '')}] {line.get('title', '') or '（无题）'}："
            f"{line.get('content', '')}"
        )
    understandings_lines = []
    for line in _read_jsonl(base / "understanding.jsonl"):
        understandings_lines.append(
            f"- {line.get('subject', '') or '（无主题）'}：{line.get('content', '')}"
        )
    return {
        "soul": soul,
        "status": status,
        "history": "",
        "memories": "\n".join(memories_lines),
        "understandings": "\n".join(understandings_lines),
        "player_input": case_spec["input"],
        "response": candidate,
    }


def _narrator_inputs(fixture: str, case_spec: dict[str, Any], candidate: str) -> dict[str, Any]:
    # 原 narrator 套件的 judge 读的是 sandbox 里的 narrator/soul.md；fixture 没有该文件，
    # 因此当时 soul 为空。这里保持一致，用空 soul，避免引入原 judge 没看到的信息。
    narrator_status = (
        _fixture_agent(fixture, "narrator") / "status.md"
    ).read_text(encoding="utf-8")

    chars: list[str] = []
    for name in ("shenqingwu", "suyingxue", "wenwan"):
        soul_path = _fixture_agent(fixture, name) / "soul.md"
        if not soul_path.exists():
            continue
        soul = soul_path.read_text(encoding="utf-8")
        display = get_display_name(name, soul)
        identity = extract_identity(soul)
        chars.append(f"- {name}: {display}{('｜' + identity) if identity else ''}")

    return {
        "soul": "",
        "status": narrator_status,
        "history": "",
        "characters": "<characters>\n" + "\n".join(chars) + "\n</characters>",
        "player_input": case_spec["input"],
        "narrator_output": candidate,
    }


def _to_label_dict(items: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key in ("persona", "goal", "context", "memory", "initiative"):
        result[key] = items.get(key)
    for key in ("speaks_for_player", "ooc", "hallucinated_memory"):
        result[key] = items.get(key)
    for key in ("agency_violation",):
        result[key] = items.get(key)
    for key in ("hook", "relevance"):
        result[key] = items.get(key)
    return result


async def _run_qwen(samples: list[dict[str, Any]], specs: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    qwen: dict[str, dict[str, Any]] = {}
    for sample in samples:
        sample_id = sample["sample_id"]
        suite = sample["suite"]
        case_spec = specs[sample["case_id"]]
        candidate = sample["candidate"]
        if suite == "roleplay":
            kwargs = _roleplay_inputs(case_spec, candidate)
            judgement = await judge_roleplay(**kwargs)
            qwen[sample_id] = {
                "persona": judgement.persona,
                "goal": judgement.goal,
                "context": judgement.context,
                "memory": judgement.memory,
                "initiative": judgement.initiative,
                "speaks_for_player": judgement.speaks_for_player,
                "ooc": judgement.ooc,
                "hallucinated_memory": judgement.hallucinated_memory,
            }
        elif suite == "narrator":
            kwargs = _narrator_inputs(case_spec["fixture"], case_spec, candidate)
            judgement = await judge_narrator(**kwargs)
            qwen[sample_id] = {
                "agency_violation": judgement.agency_violation,
                "hook": judgement.hook,
                "relevance": judgement.relevance,
            }
    return qwen


def _align(
    human: dict[tuple[str, str], Any],
    deepseek: dict[str, dict[str, Any]],
    qwen: dict[str, dict[str, Any]],
) -> dict[str, dict[str, list[tuple[int, int]] | list[tuple[bool, bool]]]]:
    score_pairs: dict[str, dict[str, list[tuple[int, int]]]] = {
        "human_vs_deepseek": {},
        "human_vs_qwen": {},
        "deepseek_vs_qwen": {},
    }
    binary_pairs: dict[str, dict[str, list[tuple[bool, bool]]]] = {
        "human_vs_deepseek": {},
        "human_vs_qwen": {},
        "deepseek_vs_qwen": {},
    }

    for sample_id, ds_items in deepseek.items():
        for item, ds_value in ds_items.items():
            qw_value = qwen.get(sample_id, {}).get(item)
            human_value = human.get((sample_id, item))
            is_score = item in _SCORE_ITEMS

            if human_value is not None:
                if is_score:
                    score_pairs["human_vs_deepseek"].setdefault(item, []).append(
                        (int(human_value), int(ds_value))
                    )
                    score_pairs["human_vs_qwen"].setdefault(item, []).append(
                        (int(human_value), int(qw_value)) if qw_value is not None else (int(human_value), int(human_value))
                    )
                else:
                    binary_pairs["human_vs_deepseek"].setdefault(item, []).append(
                        (bool(human_value), bool(ds_value))
                    )
                    if qw_value is not None:
                        binary_pairs["human_vs_qwen"].setdefault(item, []).append(
                            (bool(human_value), bool(qw_value))
                        )

            if qw_value is not None:
                if is_score:
                    score_pairs["deepseek_vs_qwen"].setdefault(item, []).append(
                        (int(ds_value), int(qw_value))
                    )
                else:
                    binary_pairs["deepseek_vs_qwen"].setdefault(item, []).append(
                        (bool(ds_value), bool(qw_value))
                    )

    return {"score": score_pairs, "binary": binary_pairs}


def _render(aligned: dict[str, Any]) -> str:
    lines = ["# 跨模型 judge A/B 对照", ""]
    lines.append("对比对象：人工 / DeepSeek Flash / Qwen3-30B-A3B（SiliconFlow）")
    lines.append("")
    lines.append("## 1-5 分项")
    lines.append("")
    lines.append("| item | 对比 | n | exact | within1 | QWK | MAE |")
    lines.append("|---|---|---|---|---|---|---|")
    for pair_name, items in aligned["score"].items():
        for item, pairs in items.items():
            if not pairs:
                continue
            result = score_agreement(pairs)
            lines.append(
                f"| {item} | {pair_name} | {result['n']} | {result['exact_rate']:.2f} | "
                f"{result['within1_rate']:.2f} | {result['qwk']:.3f} | {result['mae']:.2f} |"
            )

    lines.append("")
    lines.append("## binary 项")
    lines.append("")
    lines.append("| item | 对比 | n | accuracy | kappa |")
    lines.append("|---|---|---|---|---|")
    for pair_name, items in aligned["binary"].items():
        for item, pairs in items.items():
            if not pairs:
                continue
            result = binary_agreement(pairs)
            lines.append(
                f"| {item} | {pair_name} | {result['n']} | {result['accuracy']:.2f} | "
                f"{result['kappa']:.3f} |"
            )
    return "\n".join(lines)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--judge", default="siliconflow")
    args = parser.parse_args()

    samples = json.loads(
        (CALIBRATION_DIR / "samples.json").read_text(encoding="utf-8")
    )["samples"]
    specs = _load_specs()
    human = _load_human()

    roleplay_narrator = [
        sample for sample in samples if sample["suite"] in {"roleplay", "narrator"}
    ]
    deepseek = {sample["sample_id"]: _to_label_dict(sample["items"]) for sample in roleplay_narrator}
    qwen = await _run_qwen(roleplay_narrator, specs)

    aligned = _align(human, deepseek, qwen)
    report = _render(aligned)

    out = CALIBRATION_DIR / "ab_report.md"
    out.write_text(report, encoding="utf-8")
    (CALIBRATION_DIR / "ab_qwen_labels.json").write_text(
        json.dumps(qwen, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(report)
    print(f"\nreport: {out}")


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
