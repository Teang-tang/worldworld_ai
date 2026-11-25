"""纯函数指标：检索排序、比率置信区间、重复运行聚合。

不依赖 numpy，便于在最小环境里跑。所有函数无 I/O，可直接单测。
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# 检索排序
# ---------------------------------------------------------------------------


def top_k(labels: Sequence[str], k: int) -> list[str]:
    return list(labels[:k])


def rank_of(label: str, ranked: Sequence[str], k: int | None = None) -> int | None:
    """返回 1-based 排名；不在前 k 名返回 None。"""
    limit = len(ranked) if k is None else min(k, len(ranked))
    for index, item in enumerate(ranked[:limit], start=1):
        if item == label:
            return index
    return None


def must_hit_at_k(ranked: Sequence[str], must_hit: Sequence[str], k: int) -> bool:
    """must-hit 是否全部进入前 k。"""
    if not must_hit:
        return True
    return set(must_hit).issubset(set(top_k(ranked, k)))


def mrr_at_k(
    ranked: Sequence[str],
    relevant: Sequence[str],
    k: int,
) -> float:
    """第一条相关结果排名的倒数；未命中返回 0。"""
    relevant_set = set(relevant)
    if not relevant_set:
        return 0.0
    for index, label in enumerate(top_k(ranked, k), start=1):
        if label in relevant_set:
            return 1.0 / index
    return 0.0


def ndcg_at_k(
    ranked: Sequence[str],
    gains: Mapping[str, int],
    k: int,
) -> float:
    """分级 nDCG@k；gain: must=2 / optional=1 / distractor=0。"""
    dcg = 0.0
    for index, label in enumerate(top_k(ranked, k), start=1):
        gain = int(gains.get(label, 0))
        if gain > 0:
            dcg += (2**gain - 1) / math.log2(index + 1)

    ideal_gains = sorted((int(g) for g in gains.values() if int(g) > 0), reverse=True)[:k]
    if not ideal_gains:
        return 0.0
    idcg = sum((2**gain - 1) / math.log2(index + 1) for index, gain in enumerate(ideal_gains, start=1))
    return min(dcg / idcg, 1.0) if idcg > 0 else 0.0


def jaccard(left: Sequence[str], right: Sequence[str]) -> float:
    left_set, right_set = set(left), set(right)
    if not left_set and not right_set:
        return 1.0
    return len(left_set & right_set) / len(left_set | right_set)


# ---------------------------------------------------------------------------
# 置信区间
# ---------------------------------------------------------------------------


def wilson_ci(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """二项比例的 Wilson 95% 置信区间。"""
    if total <= 0:
        return 0.0, 0.0
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return max(0.0, center - margin), min(1.0, center + margin)


def bootstrap_mean_ci(
    values: Sequence[float],
    *,
    n_boot: int = 2000,
    seed: int = 20261125,
) -> tuple[float, float]:
    """均值的 bootstrap 95% 置信区间；样本不足时退化为点值。"""
    if not values:
        return 0.0, 0.0
    if len(values) == 1:
        return float(values[0]), float(values[0])
    rng = random.Random(seed)
    n = len(values)
    means: list[float] = []
    for _ in range(n_boot):
        means.append(sum(values[rng.randrange(n)] for _ in range(n)) / n)
    means.sort()
    low = means[int(0.025 * n_boot)]
    high = means[min(n_boot - 1, int(0.975 * n_boot))]
    return low, high


# ---------------------------------------------------------------------------
# 指标容器
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RateMetric:
    name: str
    successes: int
    total: int

    @property
    def value(self) -> float:
        return self.successes / self.total if self.total else 0.0

    @property
    def ci(self) -> tuple[float, float]:
        return wilson_ci(self.successes, self.total)

    def to_dict(self) -> dict[str, float | int]:
        low, high = self.ci
        return {
            "value": round(self.value, 4),
            "n": self.total,
            "successes": self.successes,
            "ci_low": round(low, 4),
            "ci_high": round(high, 4),
        }


@dataclass(frozen=True)
class MeanMetric:
    name: str
    values: tuple[float, ...] = field(default_factory=tuple)

    @property
    def value(self) -> float:
        return sum(self.values) / len(self.values) if self.values else 0.0

    @property
    def std(self) -> float:
        if len(self.values) < 2:
            return 0.0
        mean = self.value
        return math.sqrt(sum((v - mean) ** 2 for v in self.values) / len(self.values))

    def to_dict(self) -> dict[str, float | int]:
        low, high = bootstrap_mean_ci(self.values)
        return {
            "value": round(self.value, 4),
            "std": round(self.std, 4),
            "n": len(self.values),
            "ci_low": round(low, 4),
            "ci_high": round(high, 4),
        }


def rate(name: str, flags: Sequence[bool]) -> RateMetric:
    return RateMetric(name=name, successes=sum(1 for flag in flags if flag), total=len(flags))


def mean(name: str, values: Sequence[float]) -> MeanMetric:
    return MeanMetric(name=name, values=tuple(float(v) for v in values))
