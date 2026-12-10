"""Stage 6 故障切换链：主源 -> 备用源 -> 官方裁判源，全部只读。

硬规则（m07338 §三.7）：
* 只接受 nav_date >= expected_date 的观测，旧日期不得当最新；
* 估值/盘中数据一律不接受（本模块只处理正式净值观测，NavObservation 无 estimate 形态）；
* 两个源同日数值冲突时，只有官方裁判（EID）能给结论，且冲突本身必须留证；
* 部分成功必须显式记录缺失代码，不能当整体成功；
* 全部失败抛 ControlledSkip，调用方不得写库、不得发布。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .contracts import NavObservation


class SourceFailure(Exception):
    kind = "failure"


class RateLimited(SourceFailure):
    kind = "rate_limited"


class SourceDown(SourceFailure):
    kind = "down"


class StaleData(SourceFailure):
    kind = "stale"


class ControlledSkip(SourceFailure):
    """所有源都拿不到可用数据：本轮必须跳过，禁止写库/发布。"""

    kind = "controlled_skip"


@dataclass
class Source:
    source_id: str
    vendor: str
    fetch_many: object            # callable(codes) -> list[NavObservation]
    is_official: bool = False
    is_arbiter: bool = False
    max_codes_per_call: int = 50

    def fetch(self, codes):
        return self.fetch_many(list(codes))


@dataclass
class ChainResult:
    expected_date: str | None
    accepted: dict = field(default_factory=dict)      # code -> NavObservation
    stale: dict = field(default_factory=dict)         # code -> NavObservation（日期旧，不采信）
    missing: list = field(default_factory=list)       # 所有源都没有的代码
    conflicts: list = field(default_factory=list)     # dict(code,date,a,b,arbiter,verdict)
    errors: list = field(default_factory=list)        # dict(source,kind,detail)
    used: dict = field(default_factory=dict)          # code -> source_id
    degraded: bool = False
    skip_reason: str | None = None

    @property
    def ok(self) -> bool:
        return bool(self.accepted)

    def as_dict(self):
        return {
            "expected_date": self.expected_date,
            "accepted": len(self.accepted),
            "stale": len(self.stale),
            "missing": self.missing,
            "conflicts": self.conflicts,
            "errors": self.errors,
            "used": self.used,
            "degraded": self.degraded,
            "skip_reason": self.skip_reason,
        }


def approved_tolerance(cfg=None) -> float:
    """冲突判定复用生产已批准的严格档容差，不另设"裁判触发阈值"（m07700 §七）。

    生产 validate.cross 的严格档 = DEFAULT_NAV_ABS_STRICT（0.0005），影子测试
    tolerance_validation.json 的 R4 就是它；配置里显式给出 field_policy
    tolerances.nav_abs_strict 时以配置为准。
    """
    try:
        from ..validate import cross as _cross          # 复用生产口径，不复制常量
        base = float(_cross.DEFAULT_NAV_ABS_STRICT)
    except Exception:                                   # noqa: BLE001 - 影子层不能因导入失败瘫痪
        base = 5e-4
    try:
        pol = (cfg or {}).get("field_policy") if isinstance(cfg, dict) else None
        tol = ((pol or {}).get("tolerances") or {}).get("nav_abs_strict")
        if tol is not None:
            return float(tol)
    except Exception:                                   # noqa: BLE001
        pass
    return base


class FailoverChain:
    def __init__(self, sources, *, arbiter: Source | None = None,
                 tolerance: float | None = None, cfg=None):
        self.sources = list(sources)
        self.arbiter = arbiter
        self.cfg = cfg
        self.tolerance = approved_tolerance(cfg) if tolerance is None else float(tolerance)

    def latest(self, codes, *, expected_date: str | None = None,
               cross_check=None) -> ChainResult:
        """按顺序尝试各源。

        cross_check 里的代码会被**每个源**都请求一次（用于独立跨源抽样/冲突检测），
        其余代码一旦被前面的源覆盖就不再重复请求，避免无谓流量。
        """
        codes = list(dict.fromkeys(codes))
        cross = set(cross_check or ())
        res = ChainResult(expected_date=expected_date)
        pending = set(codes)
        seen: dict = {}          # (code, nav_date) -> {vendor: obs}
        first = True
        for src in self.sources:
            want = sorted(pending | (cross & set(codes)))
            if not want:
                break
            try:
                obs_list = src.fetch(want)
            except RateLimited as exc:
                res.errors.append({"source": src.source_id, "kind": "rate_limited",
                                   "detail": str(exc)})
                res.degraded = True
                continue
            except ControlledSkip as exc:
                res.errors.append({"source": src.source_id, "kind": "controlled_skip",
                                   "detail": str(exc)})
                res.degraded = True
                continue
            except SourceFailure as exc:
                res.errors.append({"source": src.source_id, "kind": exc.kind,
                                   "detail": str(exc)})
                res.degraded = True
                continue
            except Exception as exc:  # noqa: BLE001 - 任何异常都要降级而不是中断
                res.errors.append({"source": src.source_id, "kind": "unexpected",
                                   "detail": "%s: %s" % (type(exc).__name__, exc)})
                res.degraded = True
                continue
            by_code = {}
            for obs in obs_list:
                # 不可比观测（估值/日期无法定位/字段残缺）一律不进候选，
                # 免得把"看起来是净值"的东西写进正式通道。
                # 正式净值与估值严格隔离（m07700 §十四.5）：盘中估值/来源未说明的
                # 数值一律不进候选，即使它来自官方披露站点。
                if getattr(obs, "value_kind", "official_nav") != "official_nav":
                    res.errors.append({"source": src.source_id, "kind": "not_official_nav",
                                       "detail": "%s nav_date=%s value_kind=%s"
                                                 % (obs.code, obs.nav_date,
                                                    getattr(obs, "value_kind", None))})
                    res.degraded = True
                    continue
                if getattr(obs, "quality", "ok") == "not_comparable":
                    res.errors.append({"source": src.source_id, "kind": "not_comparable",
                                       "detail": "%s nav_date=%s" % (obs.code, obs.nav_date)})
                    res.degraded = True
                    continue
                if obs.code in codes:
                    by_code.setdefault(obs.code, []).append(obs)
                    if obs.code in cross:
                        seen.setdefault((obs.code, obs.nav_date), {})[src.vendor] = obs
            for code, items in by_code.items():
                items.sort(key=lambda o: o.nav_date, reverse=True)
                best = items[0]
                if expected_date and best.nav_date < expected_date:
                    res.stale[code] = best
                    res.errors.append({"source": src.source_id, "kind": "stale",
                                       "detail": "%s nav_date=%s < expected=%s"
                                                 % (code, best.nav_date, expected_date)})
                    res.degraded = True
                    continue
                if code not in res.accepted:
                    res.accepted[code] = best
                    res.used[code] = src.source_id
                # 已被接受就必须退出待办集合；跨源抽样代码靠 want 里的 cross 集合
                # 继续请求后续源，不需要留在 pending 里（否则会被错算成 missing）。
                pending.discard(code)
            if first and pending:
                res.degraded = True
            first = False
        res.missing = sorted(set(pending) - set(res.accepted))
        self._resolve_conflicts(res, seen)
        if not res.accepted:
            res.skip_reason = "no_source_produced_fresh_nav"
        return res

    def latest_strict(self, codes, *, expected_date=None, cross_check=None) -> ChainResult:
        """与 latest 相同，但全部失败时抛 ControlledSkip（写库路径必须用这个）。"""
        res = self.latest(codes, expected_date=expected_date, cross_check=cross_check)
        if not res.ok:
            raise ControlledSkip(res.skip_reason or "no_source_produced_fresh_nav")
        return res

    # ------------------------------------------------------------------ 冲突
    def _resolve_conflicts(self, res: ChainResult, seen: dict | None = None):
        """同代码同日、两个源数值不同 -> 冲突；有裁判源时按需复核。"""
        groups = {}
        for code, obs in res.accepted.items():
            groups.setdefault((code, obs.nav_date), []).append(obs)
        for key, per_vendor in (seen or {}).items():
            code, nav_date = key
            items = list(per_vendor.values())
            if len(items) > 1:
                groups[key] = items
        for (code, nav_date), items in groups.items():
            base = items[0]
            for other in items[1:]:
                if base.vendor == other.vendor:
                    continue
                if _close(base, other, self.tolerance):
                    continue
                arbiter_obs, verdict = None, "unresolved"
                if self.arbiter is not None:
                    try:
                        got = self.arbiter.fetch([code])
                        for o in got:
                            if o.nav_date == nav_date:
                                arbiter_obs = o
                                break
                    except SourceFailure as exc:
                        res.errors.append({"source": self.arbiter.source_id,
                                           "kind": exc.kind, "detail": str(exc)})
                if arbiter_obs is not None:
                    if _close(arbiter_obs, base, self.tolerance):
                        verdict = "arbiter_confirms_%s" % base.vendor
                    elif _close(arbiter_obs, other, self.tolerance):
                        verdict = "arbiter_confirms_%s" % other.vendor
                    else:
                        verdict = "arbiter_differs_from_both"
                res.conflicts.append({
                    "code": code, "nav_date": nav_date,
                    "a": {"vendor": base.vendor, "value": base.value,
                          "raw_sha256": base.raw_sha256},
                    "b": {"vendor": other.vendor, "value": other.value,
                          "raw_sha256": other.raw_sha256},
                    "arbiter": ({"vendor": arbiter_obs.vendor, "value": arbiter_obs.value,
                                 "raw_sha256": arbiter_obs.raw_sha256,
                                 "nav_date": arbiter_obs.nav_date}
                                if arbiter_obs else None),
                    "verdict": verdict,
                })


def _close(a: NavObservation, b: NavObservation, tol: float) -> bool:
    va, vb = a.value, b.value
    if va is None or vb is None:
        return False
    return abs(va - vb) <= tol
