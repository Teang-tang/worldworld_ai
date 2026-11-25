"""长期记忆检索评测：must-hit / nDCG / MRR / 干扰项排名 / 稳定性。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from app.memory.indexer import rebuild_memory_index
from app.memory.retrieval import retrieve_episodes, retrieve_understandings
from app.memory_query_builder import build_retrieval_queries
from eval import metrics
from eval.config import FIXTURES_DIR
from eval.sandbox import runtime_sandbox
from eval.schema import RetrievalCase
from repository.config import EPISODE_SEARCH_LIMIT, UNDERSTANDING_SEARCH_LIMIT
from repository.llm.embedding import embed_sync


def _raw_messages(case: RetrievalCase) -> list[dict[str, Any]]:
    """把用例里的当前地点包成一条 narrator 消息，供 query builder 复用生产逻辑。"""
    if not case.location:
        return []
    return [
        {
            "role": "narrator",
            "content": "",
            "location": case.location,
            "scene_description": "",
            "targets": [case.agent],
            "visible_to": [case.agent, "narrator"],
            "turn": 1,
        }
    ]


async def _build_indexes(agents: Iterable[str]) -> None:
    for agent in sorted(set(agents)):
        await rebuild_memory_index(agent_name=agent, clear_existing=True)


def _label_for(case: RetrievalCase, item: dict[str, Any]) -> str:
    if case.source == "understanding":
        return str(item.get("subject", "") or "")
    return str(item.get("title", "") or "")


async def _run_case(case: RetrievalCase, repeat: int) -> dict[str, Any]:
    queries = build_retrieval_queries(case.agent, case.input, _raw_messages(case))
    if case.source == "understanding":
        query, bm25_query, limit = (
            queries.understanding,
            queries.understanding_bm25,
            UNDERSTANDING_SEARCH_LIMIT,
        )
    else:
        query, bm25_query, limit = (
            queries.episode,
            queries.episode_bm25,
            EPISODE_SEARCH_LIMIT,
        )

    qvec = embed_sync([query])[0]
    labels_per_repeat: list[list[str]] = []
    for _ in range(repeat):
        if case.source == "understanding":
            ranked = retrieve_understandings(
                case.agent, query, qvec, bm25_query=bm25_query
            )
        else:
            ranked = retrieve_episodes(
                case.agent,
                query,
                qvec,
                bm25_query=bm25_query,
                record_recall=False,
            )
        labels_per_repeat.append([_label_for(case, item) for item in ranked][:limit])

    gains = {label: 2 for label in case.must_hit}
    gains.update({label: 1 for label in case.optional})
    gains.update({label: 0 for label in [case.distractor] if label})

    must_hit_scores = [
        metrics.must_hit_at_k(labels, case.must_hit, limit)
        for labels in labels_per_repeat
    ]
    ndcg_scores = [metrics.ndcg_at_k(labels, gains, limit) for labels in labels_per_repeat]
    mrr_scores = [
        metrics.mrr_at_k(labels, [*case.must_hit, *case.optional], limit)
        for labels in labels_per_repeat
    ]
    distractor_ranks = []
    for labels in labels_per_repeat:
        rank = metrics.rank_of(case.distractor, labels, limit) if case.distractor else None
        # 不在 top-k 视为比 k 名更好（干扰项没有挤进来）
        distractor_ranks.append(rank if rank is not None else limit + 1)

    stability = 1.0
    if len(labels_per_repeat) > 1:
        pairs = [
            metrics.jaccard(labels_per_repeat[i], labels_per_repeat[j])
            for i in range(len(labels_per_repeat))
            for j in range(i + 1, len(labels_per_repeat))
        ]
        stability = sum(pairs) / len(pairs)

    return {
        "id": case.id,
        "agent": case.agent,
        "source": case.source,
        "input": case.input,
        "query": query,
        "bm25_query": bm25_query,
        "top": labels_per_repeat[0],
        "tops_by_repeat": labels_per_repeat,
        "must_hit": case.must_hit,
        "optional": case.optional,
        "distractor": case.distractor,
        "must_hit_at_k": round(sum(must_hit_scores) / len(must_hit_scores), 4),
        "ndcg_at_k": round(sum(ndcg_scores) / len(ndcg_scores), 4),
        "mrr_at_k": round(sum(mrr_scores) / len(mrr_scores), 4),
        "distractor_rank": round(sum(distractor_ranks) / len(distractor_ranks), 4),
        "stability": round(stability, 4),
        "repeat": repeat,
    }


def _aggregate(case_results: list[dict[str, Any]], repeat: int) -> dict[str, Any]:
    must_hit = [float(item["must_hit_at_k"]) for item in case_results]
    ndcg = [float(item["ndcg_at_k"]) for item in case_results]
    mrr = [float(item["mrr_at_k"]) for item in case_results]
    distractor = [float(item["distractor_rank"]) for item in case_results]
    stability = [float(item["stability"]) for item in case_results]
    empty_flags = [not item["top"] for item in case_results]

    return {
        "suite": "retrieval",
        "n_cases": len(case_results),
        "repeat": repeat,
        "metrics": {
            "must_hit_at_3": metrics.mean("must_hit_at_3", must_hit).to_dict(),
            "ndcg_at_3": metrics.mean("ndcg_at_3", ndcg).to_dict(),
            "mrr_at_3": metrics.mean("mrr_at_3", mrr).to_dict(),
            "distractor_rank": metrics.mean("distractor_rank", distractor).to_dict(),
            "stability": metrics.mean("stability", stability).to_dict(),
            "empty_rate": metrics.rate("empty_rate", empty_flags).to_dict(),
        },
        "cases": case_results,
    }


async def run_retrieval_suite(
    cases: list[RetrievalCase],
    *,
    repeat: int = 1,
) -> dict[str, Any]:
    """按 fixture 分组，在临时 runtime 中建索引并跑完所有检索用例。"""
    if repeat < 1:
        raise ValueError("repeat must be >= 1")

    results: list[dict[str, Any]] = []
    for fixture in sorted({case.fixture for case in cases}):
        fixture_cases = [case for case in cases if case.fixture == fixture]
        async with runtime_sandbox(FIXTURES_DIR / fixture):
            await _build_indexes(case.agent for case in fixture_cases)
            for case in fixture_cases:
                results.append(await _run_case(case, repeat))

    return _aggregate(results, repeat)
