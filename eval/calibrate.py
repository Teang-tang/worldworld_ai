"""Judge 人工校准工具。

prepare：从最近一次 eval report 抽样，生成盲评材料 review.md 与待填 labels.csv。
score：读取人工标签，计算与 judge 的一致率、QWK、Cohen's kappa 等。

用法：
    uv run python -m eval.calibrate prepare
    # 人工填写 eval/calibration/v1/labels.csv 的 human_label
    uv run python -m eval.calibrate score
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

from eval.config import EVAL_DIR, REPORTS_DIR
from eval.calibration_metrics import binary_agreement, score_agreement

CALIBRATION_DIR = EVAL_DIR / "calibration" / "v1"
CASES_DIR = EVAL_DIR / "cases"

_SCORE_ITEMS = {
    "persona": "score_1_5",
    "goal": "score_1_5",
    "context": "score_1_5",
    "memory": "score_1_5",
    "initiative": "score_1_5",
    "hook": "score_1_5",
    "relevance": "score_1_5",
    "persona_consistency": "score_1_5",
    "plot_progression": "score_1_5",
}

_BINARY_ITEMS = {
    "speaks_for_player": "binary",
    "ooc": "binary",
    "hallucinated_memory": "binary",
    "agency_violation": "binary",
    "player_agency_respected": "binary",
    "memory_probe_ok": "binary",
    "contradictions": "binary",
}


def _latest_report() -> Path:
    reports = sorted(
        (path for path in REPORTS_DIR.iterdir() if path.is_dir()),
        key=lambda path: path.name,
    )
    if not reports:
        raise SystemExit("没有 eval report，请先运行 test.bat 或 eval.run")
    return reports[-1]


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _fixture_memories(fixture: str, agent: str) -> str:
    base = EVAL_DIR / "fixtures" / fixture / "characters" / agent
    memory_lines: list[str] = []
    memory_path = base / "memory.jsonl"
    if memory_path.exists():
        for line in memory_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            memory_lines.append(
                f"- [{record.get('date', '')}] {record.get('title', '')}：{record.get('content', '')}"
            )
    understanding_lines: list[str] = []
    understanding_path = base / "understanding.jsonl"
    if understanding_path.exists():
        for line in understanding_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            understanding_lines.append(
                f"- {record.get('subject', '')}：{record.get('content', '')}"
            )
    return (
        "<memories>\n"
        + ("\n".join(memory_lines) if memory_lines else "（无）")
        + "\n</memories>\n\n<understandings>\n"
        + ("\n".join(understanding_lines) if understanding_lines else "（无）")
        + "\n</understandings>"
    )


def _fixture_context(
    fixture: str,
    agent: str,
    *,
    include_memories: bool = False,
) -> str:
    base = EVAL_DIR / "fixtures" / fixture / "characters" / agent
    soul = (base / "soul.md").read_text(encoding="utf-8") if (base / "soul.md").exists() else ""
    status = (base / "status.md").read_text(encoding="utf-8") if (base / "status.md").exists() else ""
    parts = [
        f"<soul>\n{soul.strip()}\n</soul>\n\n<status>\n{status.strip()}\n</status>"
    ]
    if include_memories:
        parts.append(_fixture_memories(fixture, agent))
    return "\n\n".join(parts)


def _narrator_context(fixture: str, output: dict[str, Any]) -> str:
    status_path = EVAL_DIR / "fixtures" / fixture / "characters" / "narrator" / "status.md"
    status = status_path.read_text(encoding="utf-8") if status_path.exists() else ""
    return (
        f"<narrator_status>\n{status.strip()}\n</narrator_status>\n\n"
        f"<present_characters>\n{json.dumps(output.get('present_characters', {}), ensure_ascii=False)}\n</present_characters>\n\n"
        f"<character_locations>\n{json.dumps(output.get('character_locations', {}), ensure_ascii=False)}\n</character_locations>"
    )


def _pick_by_score(cases: list[dict[str, Any]], n: int = 3) -> list[dict[str, Any]]:
    judged = [
        case for case in cases if case.get("last", {}).get("judgement")
    ]
    if len(judged) <= n:
        return judged
    ordered = sorted(
        judged,
        key=lambda case: float(
            case["last"]["judgement"].get("mean_score", 0)
        ),
    )
    indices = sorted({0, len(ordered) // 2, len(ordered) - 1})
    return [ordered[i] for i in indices]


def _pick_narrator(cases: list[dict[str, Any]], n: int = 3) -> list[dict[str, Any]]:
    judged = [case for case in cases if case.get("last", {}).get("judgement")]
    if len(judged) <= n:
        return judged
    agency = next(
        (
            case
            for case in judged
            if case["last"]["judgement"].get("agency_violation")
        ),
        None,
    )
    by_hook = sorted(
        judged, key=lambda case: int(case["last"]["judgement"].get("hook", 0))
    )
    low_hook = by_hook[0]
    high_hook = by_hook[-1]
    middle_hook = by_hook[len(by_hook) // 2]
    picked: list[dict[str, Any]] = []
    for case in [agency, low_hook, high_hook, middle_hook]:
        if case is not None and case not in picked:
            picked.append(case)
    return picked[:n]


def _roleplay_sample(case: dict[str, Any], case_spec: dict[str, Any]) -> dict[str, Any]:
    judgement = case["last"]["judgement"]
    items = {
        **{name: judgement[name] for name in ("persona", "goal", "context", "memory", "initiative")},
        **{
            name: judgement[name]
            for name in ("speaks_for_player", "ooc", "hallucinated_memory")
        },
    }
    return {
        "sample_id": f"roleplay:{case['id']}",
        "suite": "roleplay",
        "case_id": case["id"],
        "context": _fixture_context(
            case_spec["fixture"], case_spec["agent"], include_memories=True
        ),
        "input": case["input"],
        "candidate": case["last"]["response"],
        "items": items,
    }


def _narrator_sample(case: dict[str, Any], case_spec: dict[str, Any]) -> dict[str, Any]:
    last = case["last"]
    output = {
        "date": last.get("date", ""),
        "time": last.get("time", ""),
        "location": last.get("location", ""),
        "present_characters": last.get("present_characters", {}),
        "character_locations": last.get("character_locations", {}),
        "scene_description": last.get("scene_description", ""),
        "targets": last.get("targets", []),
        "new_characters": last.get("new_characters", []),
    }
    judgement = last["judgement"]
    return {
        "sample_id": f"narrator:{case['id']}",
        "suite": "narrator",
        "case_id": case["id"],
        "context": _narrator_context(case_spec["fixture"], output),
        "input": case["input"],
        "candidate": json.dumps(output, ensure_ascii=False, indent=2),
        "items": {
            "agency_violation": judgement["agency_violation"],
            "hook": judgement["hook"],
            "relevance": judgement["relevance"],
        },
    }


def _multi_turn_sample(case: dict[str, Any], case_spec: dict[str, Any]) -> dict[str, Any]:
    judgement = case["judgement"]
    return {
        "sample_id": f"multi_turn:{case['id']}",
        "suite": "multi_turn",
        "case_id": case["id"],
        "context": _fixture_context(
            case_spec["fixture"], case_spec["agent"], include_memories=True
        ),
        "input": f"probe: {case['probe']}\n\nexpectation: {case.get('probe_expectation', '')}",
        "candidate": case["transcript"],
        "items": {
            "persona_consistency": judgement["persona_consistency"],
            "plot_progression": judgement["plot_progression"],
            "player_agency_respected": judgement["player_agency_respected"],
            "memory_probe_ok": judgement["memory_probe_ok"],
            "contradictions": bool(judgement.get("contradictions")),
        },
    }


def _load_specs(filename: str) -> dict[str, dict[str, Any]]:
    return {item["id"]: item for item in _read_jsonl(CASES_DIR / filename)}


def prepare(report_dir: Path | None = None) -> None:
    report_dir = report_dir or _latest_report()
    data = json.loads((report_dir / "result.json").read_text(encoding="utf-8"))
    suites = data.get("suites", {})

    specs = {
        "roleplay": _load_specs("roleplay.jsonl"),
        "narrator": _load_specs("narrator.jsonl"),
        "multi_turn": _load_specs("multi_turn.jsonl"),
    }
    samples: list[dict[str, Any]] = []
    samples.extend(
        _roleplay_sample(case, specs["roleplay"][case["id"]])
        for case in _pick_by_score(suites.get("roleplay", {}).get("cases", []))
    )
    samples.extend(
        _narrator_sample(case, specs["narrator"][case["id"]])
        for case in _pick_narrator(suites.get("narrator", {}).get("cases", []))
    )
    samples.extend(
        _multi_turn_sample(case, specs["multi_turn"][case["id"]])
        for case in suites.get("multi_turn", {}).get("cases", [])
        if case.get("judgement")
    )

    CALIBRATION_DIR.mkdir(parents=True, exist_ok=True)
    (CALIBRATION_DIR / "samples.json").write_text(
        json.dumps(
            {"source_report": str(report_dir), "samples": samples},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    rows: list[dict[str, str]] = []
    for sample in samples:
        for item in sample["items"]:
            rows.append(
                {
                    "sample_id": sample["sample_id"],
                    "item": item,
                    "kind": _SCORE_ITEMS.get(item, _BINARY_ITEMS.get(item, "binary")),
                    "human_label": "",
                    "notes": "",
                }
            )
    with (CALIBRATION_DIR / "labels.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["sample_id", "item", "kind", "human_label", "notes"],
        )
        writer.writeheader()
        writer.writerows(rows)

    review_lines = [
        "# Judge 人工校准盲评",
        "",
        "只根据 context / input / candidate 打分，不要参考 judge 输出。",
        "1-5 分直接填整数；binary 填 true / false。",
        "",
        f"- 待填文件：`{CALIBRATION_DIR / 'labels.csv'}`",
        f"- 样本数：{len(samples)}",
        "",
    ]
    for sample in samples:
        review_lines.extend(
            [
                f"## {sample['sample_id']}",
                "",
                f"**Context**\n\n```\n{sample['context']}\n```",
                "",
                f"**Input**\n\n{sample['input']}",
                "",
                f"**Candidate**\n\n{sample['candidate']}",
                "",
                "**Items**：" + "、".join(sample["items"].keys()),
                "",
            ]
        )
    (CALIBRATION_DIR / "review.md").write_text("\n".join(review_lines), encoding="utf-8")

    print(f"prepared {len(samples)} samples / {len(rows)} labels")
    print(f"review: {CALIBRATION_DIR / 'review.md'}")
    print(f"labels: {CALIBRATION_DIR / 'labels.csv'}")


def _parse_human(value: str, kind: str) -> Any:
    value = value.strip()
    if not value:
        return None
    if kind == "score_1_5":
        score = int(value)
        if not 1 <= score <= 5:
            raise ValueError(f"score out of range: {value}")
        return score
    lowered = value.lower()
    if lowered in {"true", "1", "yes", "y"}:
        return True
    if lowered in {"false", "0", "no", "n"}:
        return False
    raise ValueError(f"invalid binary label: {value}")


def score(labels_path: Path | None = None) -> None:
    labels_path = labels_path or (CALIBRATION_DIR / "labels.csv")
    samples_path = CALIBRATION_DIR / "samples.json"
    if not samples_path.exists() or not labels_path.exists():
        raise SystemExit("缺少 samples.json / labels.csv，请先运行 prepare")

    samples = {
        sample["sample_id"]: sample
        for sample in json.loads(samples_path.read_text(encoding="utf-8"))["samples"]
    }
    human: dict[tuple[str, str], Any] = {}
    with labels_path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                value = _parse_human(row.get("human_label", ""), row.get("kind", "binary"))
            except ValueError as exc:
                raise SystemExit(f"{row['sample_id']}/{row['item']}: {exc}") from exc
            if value is not None:
                human[(row["sample_id"], row["item"])] = value

    if not human:
        raise SystemExit("labels.csv 还没有人工标签；填完 human_label 再运行 score")

    score_pairs: dict[str, list[tuple[int, int]]] = {}
    binary_pairs: dict[str, list[tuple[bool, bool]]] = {}
    for sample in samples.values():
        for item, judge_value in sample["items"].items():
            human_value = human.get((sample["sample_id"], item))
            if human_value is None:
                continue
            if _SCORE_ITEMS.get(item):
                score_pairs.setdefault(item, []).append((int(human_value), int(judge_value)))
            else:
                binary_pairs.setdefault(item, []).append(
                    (bool(human_value), bool(judge_value))
                )

    results: dict[str, Any] = {"score_items": {}, "binary_items": {}}
    for item, pairs in score_pairs.items():
        results["score_items"][item] = score_agreement(pairs)
    for item, pairs in binary_pairs.items():
        results["binary_items"][item] = binary_agreement(pairs)

    (CALIBRATION_DIR / "report.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    lines = ["# Judge 人工校准结果", ""]
    if results["score_items"]:
        lines.append("| item | n | exact | within1 | QWK | MAE | bias |")
        lines.append("|---|---|---|---|---|---|---|")
        for item, result in results["score_items"].items():
            lines.append(
                f"| {item} | {result['n']} | {result['exact_rate']:.2f} | "
                f"{result['within1_rate']:.2f} | {result['qwk']:.3f} | "
                f"{result['mae']:.2f} | {result['bias']:+.2f} |"
            )
    if results["binary_items"]:
        lines.extend(["", "| item | n | accuracy | kappa |"])
        lines.append("|---|---|---|---|")
        for item, result in results["binary_items"].items():
            lines.append(
                f"| {item} | {result['n']} | {result['accuracy']:.2f} | "
                f"{result['kappa']:.3f} |"
            )
    (CALIBRATION_DIR / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"report: {CALIBRATION_DIR / 'report.md'}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Judge 人工校准")
    sub = parser.add_subparsers(dest="command", required=True)
    prepare_parser = sub.add_parser("prepare")
    prepare_parser.add_argument("--report", type=Path, default=None)
    score_parser = sub.add_parser("score")
    score_parser.add_argument("--labels", type=Path, default=None)
    args = parser.parse_args()

    if args.command == "prepare":
        prepare(args.report)
    else:
        score(args.labels)


if __name__ == "__main__":
    main()
