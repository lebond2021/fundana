"""Stage 6.1 §七/§六：EID 双通道与分层轮换抽样。

两条通道必须用**不同批次身份**，否则"裁判复核"与"常规抽样"的证据会混在一张表里：

  * Arbiter       —— 商业源同日真实冲突时才按需查询，一个冲突一个请求；
  * AuditSampling —— 即使没有冲突也按分层轮换抽样，逐步覆盖到 200 只。

EID 官方端点有 6 秒级访问约束，所以抽样不是"每轮全查"，而是：
预算（每轮最多 N 只）× 轮换（按 round 索引切片）× 缓存（同日同基金不重复查）。
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field

ARBITER_PREFIX = "arbiter"
SAMPLE_PREFIX = "audit_sample"
EID_MIN_INTERVAL_S = 6.0
DEFAULT_SAMPLE_TARGET = 200


def arbiter_batch_id(run_id: str) -> str:
    return "%s-%s" % (ARBITER_PREFIX, run_id)


def sample_batch_id(run_id: str) -> str:
    return "%s-%s" % (SAMPLE_PREFIX, run_id)


def _rank(seed: str, code: str) -> str:
    return hashlib.sha256(("%s|%s" % (seed, code)).encode("utf-8")).hexdigest()


def stratified_sample(items, n: int, *, key, seed: str = "") -> list:
    """按分层键轮转取样：先保证每层至少一只，再按层内哈希序补齐。

    items 可以是任何对象，key(item) 给出分层名。返回顺序稳定（同 seed 同结果），
    与输入顺序无关，便于复现与轮换。
    """
    buckets: dict[str, list] = {}
    for it in items:
        buckets.setdefault(str(key(it)), []).append(it)
    for name in buckets:
        buckets[name].sort(key=lambda it: _rank(seed, str(getattr(it, "code", it))))
    order = sorted(buckets)
    out: list = []
    idx = 0
    while len(out) < n:
        progressed = False
        for name in order:
            bucket = buckets[name]
            if idx < len(bucket):
                out.append(bucket[idx])
                progressed = True
                if len(out) >= n:
                    break
        if not progressed:
            break
        idx += 1
    return out


def rotation_slice(codes, budget: int, *, round_index: int = 0, seed: str = "") -> list:
    """轮换切片：每轮取 budget 只，round 递增即换下一批，跑满一圈后重新开始。"""
    # 顺序只由 seed 决定（不含 round），round 只决定从哪一段开始切；
    # 这样连续 rounds_needed 轮正好覆盖全集且不重复，跑满一圈后自然回到起点。
    ordered = sorted(dict.fromkeys(codes), key=lambda c: _rank(seed, c))
    if budget <= 0:
        return []
    if budget >= len(ordered):
        return ordered[:budget]
    start = (round_index * budget) % len(ordered)
    rotated = ordered[start:] + ordered[:start]
    return rotated[:budget]


@dataclass
class EidBudget:
    """EID 请求预算：最小间隔 + 每轮上限 + 同日缓存。"""

    min_interval_s: float = EID_MIN_INTERVAL_S
    per_round: int = 20
    clock: object = time.monotonic
    sleeper: object = time.sleep
    _last: float | None = field(default=None, init=False)
    _used: int = field(default=0, init=False)
    _cache: set = field(default_factory=set, init=False)

    def reset_round(self):
        self._used = 0

    def cached(self, code: str, nav_date: str | None = None) -> bool:
        return ("%s@%s" % (code, nav_date or "")) in self._cache

    def mark(self, code: str, nav_date: str | None = None):
        self._cache.add("%s@%s" % (code, nav_date or ""))

    def can_spend(self) -> bool:
        return self._used < self.per_round

    def spend(self, *, wait: bool = True) -> float:
        """占一次请求额度；wait=True 时阻塞到满足最小间隔。返回实际等待秒数。"""
        if not self.can_spend():
            raise RuntimeError("本轮 EID 预算已用完（%d 次）" % self.per_round)
        waited = 0.0
        now = float(self.clock())
        if self._last is not None:
            gap = self.min_interval_s - (now - self._last)
            if gap > 0:
                if not wait:
                    raise RuntimeError("EID 最小间隔未满足：还需 %.1fs" % gap)
                self.sleeper(gap)
                waited = gap
                now = float(self.clock())
        self._last = now
        self._used += 1
        return waited


def plan_sampling(candidates, *, target: int = DEFAULT_SAMPLE_TARGET, per_round: int = 20,
                  seed: str = "", round_index: int = 0) -> dict:
    """给出本轮抽哪些、要跑几轮才能覆盖 target 只、预计耗时。"""
    universe = stratified_sample(candidates, target, key=lambda it: getattr(it, "stratum", "unknown"),
                                 seed=seed)
    codes = [getattr(it, "code", it) for it in universe]
    picked = rotation_slice(codes, per_round, round_index=round_index, seed=seed)
    rounds_needed = 0 if not codes else -(-len(codes) // max(1, per_round))
    return {
        "target": target,
        "universe_size": len(codes),
        "round_index": round_index,
        "per_round": per_round,
        "picked": picked,
        "rounds_needed": rounds_needed,
        "est_seconds": round(len(picked) * EID_MIN_INTERVAL_S, 1),
        "batch_id_hint": sample_batch_id("round%d" % round_index),
    }
