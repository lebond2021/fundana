#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""F-94 生产只读影子对照：公司行为事件进收益链（新）vs fundana:1.0.28（旧）。

口径
----
* 同一份生产库（只读 URI：file:/app/var/db/fundana.db?mode=ro），同一 as_of，
  同一 cfg（取 /app/config/app.yaml 的 risk 段，两侧完全一致），同一基金名单。
* 每只基金调用 fundana.metrics.engine.compute_fund(conn, cfg, fcode, as_of, dry_run=True)，
  逐周期取 total_return_pct / annual_dec / vol_dec / mdd_dec / sharpe / undefined_reasons / basis。
  dry_run=True 只读：engine 内部 daily_ok=(not dry_run) and ...，不写 fund_metric(_daily)。
* 另外做一次"逐事件日"探针：用 window.effective_series() 直接还原日收益序列，
  把落在 (前收日, 观测日] 区间内的事件逐条对齐，得到"同一观测日两侧的日收益"。
  这是"分红日被算成亏损"能否证伪的唯一直接证据层。

用法
----
  python /out/f94_shadow.py --mode new      # -> f94_shadow_new.json
  python /out/f94_shadow.py --mode old      # -> f94_shadow_old.json
  python /out/f94_shadow.py --mode combine  # -> f94_shadow.json（逐只 delta + 汇总）
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import sqlite3
import sys
import traceback
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

AS_OF_DEFAULT = "2026-12-11"
DB_URI = "file:/app/var/db/fundana.db?mode=ro"
MAX_FUNDS_DEFAULT = 40
PROBE_DAYS = 400          # 逐事件探针回看天数（覆盖 1y 窗口 + 余量）
CN = timezone(timedelta(hours=8))

PERIOD_FIELDS = ("total_return_pct", "annual_dec", "vol_dec", "mdd_dec", "sharpe",
                 "sortino", "calmar_dec", "n_obs", "start_date", "end_date")

# 生产 risk 段兜底镜像（config/app.yaml 读不到时才用；两侧同样处理，不影响可比性）
RISK_FALLBACK = {
    "formula_contract": "fundana-risk-2026.12.1",
    "risk_free_rate": 0.0164,
    "mar": 0.0,
    "trading_days_per_year": 252,
    "annualization_basis": 365.25,
    "min_points_floor": 10,
    "min_points_ratio": 0.8,
    "max_gap_days": 14,
    "coverage_grace_days": 7,
    "caps": {"sharpe": 5.0, "sortino": 10.0, "calmar": 20.0},
}


class StubCfg:
    """最小 cfg：只提供 get(*keys, default=None)，键值来自生产 app.yaml 的 risk 段。"""

    def __init__(self, app: dict) -> None:
        self.app = app

    def get(self, *keys: str, default=None):
        node = self.app
        for k in keys:
            if not isinstance(node, dict) or k not in node:
                return default
            node = node[k]
        return node


def build_cfg():
    path = Path("/app/config/app.yaml")
    src = "config/app.yaml"
    risk = None
    try:
        import yaml
        app = yaml.safe_load(path.read_text(encoding="utf-8"))
        risk = (app or {}).get("risk")
        if not isinstance(risk, dict) or not risk:
            risk = None
    except Exception as exc:                                    # noqa: BLE001
        src = "fallback:%s" % exc
    if risk is None:
        risk = dict(RISK_FALLBACK)
        src = "hardcoded-mirror"
    return StubCfg({"risk": risk}), src, risk


def norm_sha(path: Path) -> str:
    """跨行尾（CRLF/LF）稳定的文件指纹：只用来证明"两侧代码是哪一份"。"""
    try:
        return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16]
    except OSError:
        return ""


def mod_meta(mod) -> dict:
    f = Path(getattr(mod, "__file__", "") or "")
    return {"module": getattr(mod, "__name__", ""), "file": str(f), "sha16": norm_sha(f)}


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_URI, uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=1")
    return conn


# ─────────────────────────── 样本 ───────────────────────────
POOL_SQL = """
SELECT a.fcode,
       COUNT(*) AS n_events,
       MAX(a.ex_date) AS last_ex,
       SUM(CASE WHEN a.event_type IN ('split','convert') THEN 1 ELSE 0 END) AS n_split,
       SUM(CASE WHEN a.verification_status IN ('VENDOR_CONSISTENT','VENDOR_DECLARED','CONFLICT')
                THEN 1 ELSE 0 END) AS n_vendor
  FROM fund_corporate_action a
 WHERE a.ex_date > ? AND a.ex_date <= ?
 GROUP BY a.fcode
"""


VENDOR_SLOTS = 20


def nav_scale(conn: sqlite3.Connection, fcode: str, n: int = 60) -> float | None:
    """unit_nav / acc_nav 的中位比值：≈1 表示累计净值是独立序列，≈10/100 表示是缩放副本。"""
    try:
        rows = conn.execute(
            "SELECT unit_nav, acc_nav FROM fund_nav_daily WHERE fcode=? AND unit_nav>0"
            " AND acc_nav>0 ORDER BY nav_date DESC LIMIT ?", (fcode, n)).fetchall()
    except sqlite3.Error:
        return None
    vals = sorted(float(r["unit_nav"]) / float(r["acc_nav"]) for r in rows)
    return round(vals[len(vals) // 2], 4) if vals else None


def select_sample(conn: sqlite3.Connection, as_of: str, max_funds: int) -> tuple[list[dict], dict]:
    """最近 365 天有事件 + 当前 365 天指标可用；拆分/折算基金优先纳入，其余按事件数降序。"""
    start = (date.fromisoformat(as_of) - timedelta(days=365)).isoformat()
    pool = []
    for r in conn.execute(POOL_SQL, (start, as_of)):
        fcode = str(r["fcode"])
        usable = conn.execute(
            "SELECT 1 FROM fund_metric WHERE fcode=? AND period_days=365"
            " AND total_return_pct IS NOT NULL LIMIT 1", (fcode,)).fetchone()
        if not usable:
            continue
        scale = nav_scale(conn, fcode)
        pool.append({"fcode": fcode, "n_events_365": int(r["n_events"]),
                     "last_ex_date": str(r["last_ex"]), "n_split_365": int(r["n_split"] or 0),
                     "n_vendor_365": int(r["n_vendor"] or 0), "unit_acc_scale": scale})
    # 分层：厂商级/冲突事件（真实分红证据）优先，其次 split/convert，再用事件密集基金补满
    vendor = [p for p in pool if p["n_vendor_365"] > 0]
    vendor.sort(key=lambda p: (p["fcode"],))
    vendor.sort(key=lambda p: p["last_ex_date"], reverse=True)
    vendor.sort(key=lambda p: -p["n_vendor_365"])
    vendor = vendor[:VENDOR_SLOTS]
    taken = {p["fcode"] for p in vendor}
    split_first = sorted([p for p in pool if p["n_split_365"] > 0 and p["fcode"] not in taken],
                         key=lambda p: p["fcode"])
    taken |= {p["fcode"] for p in split_first}
    rest = [p for p in pool if p["fcode"] not in taken]
    rest.sort(key=lambda p: p["fcode"])
    rest.sort(key=lambda p: p["last_ex_date"], reverse=True)
    rest.sort(key=lambda p: -p["n_events_365"])
    ordered = vendor + split_first + rest
    sample = ordered[:max_funds]
    rule = ("pool=近 365 天（%s..%s）内有 fund_corporate_action 且 fund_metric(period=365)"
            " total_return_pct 非空的基金（%d 只）；分层抽样：先纳入窗口内存在厂商级/冲突事件"
            "（VENDOR_CONSISTENT/VENDOR_DECLARED/CONFLICT）的基金，按事件数降序→最近事件日降序"
            "→fcode 升序，最多 %d 只；再纳入其余窗口内有 split/convert 的基金（按 fcode 升序）；"
            "剩余名额按 365 天事件数降序→最近事件日降序→fcode 升序补满，合计 %d 只"
            % (start, as_of, len(pool), VENDOR_SLOTS, max_funds))
    return sample, {"rule": rule, "pool_size": len(pool), "window_start": start}


# ─────────────────────────── 单只基金 ───────────────────────────
def period_view(dry: dict) -> dict:
    out = {}
    for pid, m in (dry or {}).items():
        reasons = list(m.get("undefined_reasons") or [])
        ev = 0
        for x in reasons:
            if isinstance(x, str) and x.startswith("event_returns:"):
                try:
                    ev = int(x.split(":", 1)[1])
                except ValueError:
                    ev = 0
        row = {k: m.get(k) for k in PERIOD_FIELDS}
        row["basis"] = m.get("basis")
        row["undefined_reasons"] = reasons
        row["event_returns"] = ev
        row["mdd_observed_only"] = m.get("mdd_observed_only")
        row["risk_estimable_reason"] = m.get("risk_estimable_reason")
        out[str(pid)] = row
    return out


def daily_probe(engine, window_mod, tr, conn, fcode: str, as_of: str) -> dict:
    """逐事件日两侧日收益对齐（本模式只出自己的那一侧，合成时按日期 join）。"""
    rows = engine.load_series(conn, fcode, as_of)
    if len(rows) < 2:
        return {"rows": [], "compounded": None, "n_days": 0}
    probe_start = (date.fromisoformat(as_of) - timedelta(days=PROBE_DAYS)).isoformat()
    idx = next((i for i, r in enumerate(rows) if r.nav_date >= probe_start), len(rows))
    sl = rows[max(0, idx - 1):]
    if len(sl) < 2:
        return {"rows": [], "compounded": None, "n_days": 0}
    events = tr.load_events(conn, fcode, sl[0].nav_date, as_of)
    has_events_kw = "events" in inspect.signature(window_mod.effective_series).parameters
    if has_events_kw:
        dates, rets, recon = window_mod.effective_series(sl, None, events)
    else:
        dates, rets, recon = window_mod.effective_series(sl, None)
    by_date = {d: r for d, r in zip(dates, rets)}

    out = []
    evrows = conn.execute(
        "SELECT ex_date, event_type, cash_per_unit, split_factor, verification_status,"
        " raw_sha256, unit_basis FROM fund_corporate_action"
        " WHERE fcode=? AND ex_date>? AND ex_date<=? ORDER BY ex_date",
        (fcode, probe_start, as_of)).fetchall()
    for e in evrows:
        ex = str(e["ex_date"])
        cover = next((i for i, r in enumerate(sl) if r.nav_date >= ex), None)
        if cover is None or cover == 0:
            out.append({"ex_date": ex, "event_type": e["event_type"],
                        "cash_per_unit": e["cash_per_unit"], "split_factor": e["split_factor"],
                        "verification_status": e["verification_status"],
                        "raw_sha256": bool(e["raw_sha256"]), "unit_basis": e["unit_basis"],
                        "obs_date": None, "prev_obs_date": None, "ret_pct": None,
                        "uncovered": True})
            continue
        obs = sl[cover].nav_date
        prev = sl[cover - 1].nav_date
        ret = by_date.get(obs)
        out.append({"ex_date": ex, "event_type": e["event_type"],
                    "cash_per_unit": e["cash_per_unit"], "split_factor": e["split_factor"],
                    "verification_status": e["verification_status"],
                    "raw_sha256": bool(e["raw_sha256"]), "unit_basis": e["unit_basis"],
                    "obs_date": obs, "prev_obs_date": prev,
                    "ret_pct": (round(ret * 100.0, 6) if ret is not None else None),
                    "uncovered": False})

    start_1y = (date.fromisoformat(as_of) - timedelta(days=365)).isoformat()
    comp, n = 1.0, 0
    for d, r in zip(dates, rets):
        if start_1y < d <= as_of:
            comp *= (1.0 + r)
            n += 1
    return {"rows": out, "compounded": round((comp - 1.0) * 100.0, 6), "n_days": n,
            "reconstructed_rows": recon, "n_events_loaded": len(events),
            "events_kw": has_events_kw}


# ─────────────────────────── 跑一侧 ───────────────────────────
def run_mode(mode: str, as_of: str, max_funds: int, out_dir: Path) -> dict:
    if mode == "new":
        sys.path.insert(0, "/new")
    else:
        # 旧代码就在镜像里：显式把 /app 放回导入路径（覆盖 entrypoint 时 PYTHONPATH 会丢）。
        sys.path.insert(0, "/app")
    import fundana
    from fundana.metrics import contract, engine, risk
    from fundana.metrics import totalreturn as tr
    from fundana.metrics import window as window_mod

    fpath = str(Path(fundana.__file__).resolve())
    if mode == "new":
        assert fpath.startswith("/new/"), "新代码未从 /new 载入：%s" % fpath
    else:
        assert fpath.startswith("/app/"), "旧代码被 /new 覆盖：%s" % fpath

    cfg, cfg_src, risk_cfg = build_cfg()
    conn = connect()
    sample, sample_meta = select_sample(conn, as_of, max_funds)

    funds = {}
    for s in sample:
        fcode = s["fcode"]
        rec = {"ok": False}
        try:
            res = engine.compute_fund(conn, cfg, fcode, as_of, dry_run=True)
            rec = {"ok": bool(res.get("ok")), "reason": res.get("reason"),
                   "periods": period_view(res.get("dry") or {}),
                   "n_series_rows": len(engine.load_series(conn, fcode, as_of))}
            rec["daily"] = daily_probe(engine, window_mod, tr, conn, fcode, as_of)
            # 最长周期 1825 天以内的事件随结果一起落盘：合成阶段不再需要连库。
            ev_start = (date.fromisoformat(as_of) - timedelta(days=1825)).isoformat()
            rec["events"] = [dict(r) for r in conn.execute(
                "SELECT event_type, ex_date, cash_per_unit, split_factor,"
                " verification_status, raw_sha256 FROM fund_corporate_action"
                " WHERE fcode=? AND ex_date>? AND ex_date<=? ORDER BY ex_date",
                (fcode, ev_start, as_of))]
        except Exception as exc:                                # noqa: BLE001
            rec = {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc),
                   "trace": traceback.format_exc()[-1200:]}
        funds[fcode] = rec

    payload = {
        "meta": {
            "mode": mode,
            "as_of": as_of,
            "generated_at": datetime.now(CN).isoformat(timespec="seconds"),
            "db": DB_URI,
            "fundana_file": fpath,
            "fundana_version": getattr(fundana, "__version__", None),
            "modules": {n: mod_meta(m) for n, m in (
                ("engine", engine), ("window", window_mod), ("totalreturn", tr),
                ("risk", risk), ("contract", contract))},
            "formula_contract": getattr(contract, "FORMULA_CONTRACT", None),
            "periods": sorted(getattr(contract, "PERIODS", {}).keys()),
            "cfg_source": cfg_src,
            "cfg_risk": risk_cfg,
            "max_funds": max_funds,
            "probe_days": PROBE_DAYS,
            "sample_meta": sample_meta,
            "python": sys.version.split()[0],
            "image": "fundana:1.0.28",
        },
        "sample": sample,
        "funds": funds,
    }
    path = out_dir / ("f94_shadow_%s.json" % mode)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print("[%s] wrote %s  funds=%d  fundana=%s" % (mode, path, len(funds), fpath))
    return payload


# ─────────────────────────── 合成 ───────────────────────────
def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _pct(vals, q):
    if not vals:
        return None
    vals = sorted(vals)
    k = (len(vals) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(vals) - 1)
    return round(vals[lo] + (vals[hi] - vals[lo]) * (k - lo), 6)


def combine(out_dir: Path) -> dict:
    new = json.loads((out_dir / "f94_shadow_new.json").read_text(encoding="utf-8"))
    old = json.loads((out_dir / "f94_shadow_old.json").read_text(encoding="utf-8"))

    new_codes = [s["fcode"] for s in new["sample"]]
    old_codes = [s["fcode"] for s in old["sample"]]
    assert new_codes == old_codes, "两侧样本不一致：%s vs %s" % (new_codes, old_codes)
    assert new["meta"]["as_of"] == old["meta"]["as_of"], "两侧 as_of 不一致"
    assert new["meta"]["cfg_risk"] == old["meta"]["cfg_risk"], "两侧 cfg 不一致"

    # 事件表：逐只基金的窗口内事件（用于判断"变化是否集中在事件日"）。
    # 事件清单随每侧结果落盘，合成阶段不连库，避免"对照报告依赖第二次读库"。
    events_by_fund: dict[str, list[dict]] = {
        s["fcode"]: (new["funds"].get(s["fcode"], {}) or {}).get("events") or []
        for s in new["sample"]}

    deltas = []
    for s in new["sample"]:
        fcode = s["fcode"]
        nf, of = new["funds"].get(fcode, {}), old["funds"].get(fcode, {})
        np_, op = nf.get("periods") or {}, of.get("periods") or {}
        for pid in sorted(set(np_) | set(op), key=lambda x: int(x)):
            n_row, o_row = np_.get(pid) or {}, op.get(pid) or {}
            d = {}
            for f in ("total_return_pct", "annual_dec", "vol_dec", "mdd_dec", "sharpe"):
                a, b = _num(n_row.get(f)), _num(o_row.get(f))
                d[f] = None if (a is None or b is None) else round(a - b, 6)
            start = o_row.get("start_date") or n_row.get("start_date")
            end = o_row.get("end_date") or n_row.get("end_date")
            ev_in_window = 0
            if start and end:
                ev_in_window = sum(1 for e in events_by_fund.get(fcode, [])
                                   if start < e["ex_date"] <= end)
            deltas.append({
                "fcode": fcode, "period_days": int(pid),
                "window": [start, end],
                "old": {k: o_row.get(k) for k in
                        ("total_return_pct", "annual_dec", "vol_dec", "mdd_dec", "sharpe",
                         "basis", "n_obs", "undefined_reasons")},
                "new": {k: n_row.get(k) for k in
                        ("total_return_pct", "annual_dec", "vol_dec", "mdd_dec", "sharpe",
                         "basis", "n_obs", "undefined_reasons")},
                "delta": d,
                "event_returns_rows": n_row.get("event_returns") or 0,
                "events_in_window": ev_in_window,
                "changed": any(v is not None and abs(v) > 1e-9 for v in d.values()),
            })

    # ── 逐事件日对齐 ──
    scale_by_fund = {s["fcode"]: s.get("unit_acc_scale") for s in new["sample"]}
    event_cmp = []
    for s in new["sample"]:
        fcode = s["fcode"]
        nrows = (new["funds"].get(fcode, {}).get("daily") or {}).get("rows") or []
        orows = (old["funds"].get(fcode, {}).get("daily") or {}).get("rows") or []
        oidx = {(r["ex_date"], r["obs_date"]): r for r in orows}
        for r in nrows:
            o = oidx.get((r["ex_date"], r["obs_date"]))
            if o is None:
                continue
            a, b = _num(r.get("ret_pct")), _num(o.get("ret_pct"))
            event_cmp.append({
                "fcode": fcode, "ex_date": r["ex_date"], "event_type": r["event_type"],
                "obs_date": r["obs_date"], "prev_obs_date": r["prev_obs_date"],
                "cash_per_unit": r.get("cash_per_unit"), "split_factor": r.get("split_factor"),
                "verification_status": r.get("verification_status"),
                "raw_sha256": r.get("raw_sha256"),
                "old_ret_pct": b, "new_ret_pct": a,
                "delta_pp": None if (a is None or b is None) else round(a - b, 6),
                "old_is_loss": (b is not None and b < -1e-4),
                "new_is_loss": (a is not None and a < -1e-4),
                "has_cash": bool((r.get("cash_per_unit") or 0) > 0),
                "has_split": (r.get("split_factor") is not None
                              and abs(float(r.get("split_factor") or 1) - 1.0) > 1e-9),
                "unit_acc_scale": scale_by_fund.get(fcode),
                "uncovered": bool(r.get("uncovered")),
            })

    # ── 汇总 ──
    ch = [d for d in deltas if d["changed"]]
    tr_ch = [d for d in deltas if d["delta"]["total_return_pct"] is not None
             and abs(d["delta"]["total_return_pct"]) > 1e-9]
    funds_changed = sorted({d["fcode"] for d in tr_ch})
    funds_changed_1bp = sorted({d["fcode"] for d in tr_ch
                                if abs(d["delta"]["total_return_pct"]) > 0.01})
    max_abs = max((d for d in tr_ch), key=lambda d: abs(d["delta"]["total_return_pct"]),
                  default=None)
    per_period = {}
    for pid in sorted({d["period_days"] for d in deltas}):
        rows = [d for d in deltas if d["period_days"] == pid]
        rows_cmp = [d for d in rows if d["delta"]["total_return_pct"] is not None]
        ds = [abs(d["delta"]["total_return_pct"]) for d in rows_cmp]
        per_period[str(pid)] = {
            "rows": len(rows),
            "comparable": len(rows_cmp),
            "changed": sum(1 for d in rows if d["delta"]["total_return_pct"] is not None
                           and abs(d["delta"]["total_return_pct"]) > 1e-9),
            "changed_gt_0_01pp": sum(1 for d in rows if d["delta"]["total_return_pct"] is not None
                                     and abs(d["delta"]["total_return_pct"]) > 0.01),
            "max_abs_delta_pp": round(max(ds), 6) if ds else None,
            "mean_abs_delta_pp": round(sum(ds) / len(ds), 6) if ds else None,
        }

    def dist(field):
        vals = [abs(d["delta"][field]) for d in deltas
                if d["delta"].get(field) is not None and abs(d["delta"][field]) > 1e-9]
        null_side = sum(1 for d in deltas
                        if (d["old"].get(field) is None) != (d["new"].get(field) is None))
        return {"changed_rows": len(vals),
                "p50_abs": _pct(vals, 0.5), "p90_abs": _pct(vals, 0.9),
                "max_abs": round(max(vals), 6) if vals else None,
                "mean_abs": round(sum(vals) / len(vals), 6) if vals else None,
                "null_flip_rows": null_side}

    ev_rows = [d for d in deltas if (d["event_returns_rows"] or 0) > 0]
    ev_total = sum(int(d["event_returns_rows"] or 0) for d in deltas)
    changed_with_ev = sum(1 for d in ch if d["events_in_window"] > 0)
    changed_no_ev = sum(1 for d in ch if d["events_in_window"] == 0)

    ce_all = [e for e in event_cmp if e["old_is_loss"] and not e["new_is_loss"]]
    ce = [e for e in ce_all if e["has_cash"]]
    ce_split_only = [e for e in ce_all if not e["has_cash"] and e["has_split"]]
    ce.sort(key=lambda e: (e["old_ret_pct"] if e["old_ret_pct"] is not None else 0))
    daily_changed = [e for e in event_cmp if e["delta_pp"] is not None and abs(e["delta_pp"]) > 1e-9]
    daily_changed_no_event = [e for e in daily_changed if not e["has_cash"] and not e["has_split"]]

    # 1y 复利交叉校验：日序列复合 vs compute_fund 的 365 天 total_return_pct
    cross = []
    for s in new["sample"]:
        fcode = s["fcode"]
        n365 = ((new["funds"].get(fcode, {}).get("periods") or {}).get("365") or {})
        o365 = ((old["funds"].get(fcode, {}).get("periods") or {}).get("365") or {})
        nc = (new["funds"].get(fcode, {}).get("daily") or {}).get("compounded")
        oc = (old["funds"].get(fcode, {}).get("daily") or {}).get("compounded")
        cross.append({"fcode": fcode,
                      "new_metric_1y": n365.get("total_return_pct"),
                      "new_daily_1y": nc,
                      "new_gap_pp": (None if (n365.get("total_return_pct") is None or nc is None)
                                     else round(n365["total_return_pct"] - nc, 6)),
                      "old_metric_1y": o365.get("total_return_pct"),
                      "old_daily_1y": oc,
                      "old_gap_pp": (None if (o365.get("total_return_pct") is None or oc is None)
                                     else round(o365["total_return_pct"] - oc, 6))})

    summary = {
        "n_funds": len(new["sample"]),
        "n_period_rows": len(deltas),
        "n_rows_changed": len(ch),
        "n_rows_total_return_changed": len(tr_ch),
        "n_funds_total_return_changed": len(funds_changed),
        "n_funds_total_return_changed_gt_0_01pp": len(funds_changed_1bp),
        "funds_total_return_changed": funds_changed,
        "max_abs_delta_total_return": None if max_abs is None else {
            "fcode": max_abs["fcode"], "period_days": max_abs["period_days"],
            "old": max_abs["old"]["total_return_pct"], "new": max_abs["new"]["total_return_pct"],
            "delta_pp": max_abs["delta"]["total_return_pct"],
            "window": max_abs["window"]},
        "per_period": per_period,
        "vol_mdd_sharpe": {f: dist(f) for f in ("vol_dec", "mdd_dec", "sharpe", "annual_dec")},
        "event_evidence": {
            "rows_with_event_returns_reason": len(ev_rows),
            "sum_event_returns_rows": ev_total,
            "changed_rows_with_event_in_window": changed_with_ev,
            "changed_rows_without_event_in_window": changed_no_ev,
        },
        "daily_level": {
            "n_event_obs": len(event_cmp),
            "n_changed": len(daily_changed),
            "n_changed_without_any_event": len(daily_changed_no_event),
            "n_changed_split_only": sum(1 for e in daily_changed if e["has_split"] and not e["has_cash"]),
            "n_old_loss_new_not_loss": len(ce),
            "n_old_loss_new_not_loss_split_only": len(ce_split_only),
        },
        "cross_check_1y": {
            "max_abs_gap_pp": round(max(abs(c["new_gap_pp"]) for c in cross
                                        if c["new_gap_pp"] is not None), 6) if cross else None,
            "rows": len(cross),
        },
    }

    payload = {
        "meta": {
            "as_of": new["meta"]["as_of"],
            "generated_at": datetime.now(CN).isoformat(timespec="seconds"),
            "compare": "new - old（pp / 绝对值）",
            "db": new["meta"]["db"],
            "cfg_source": new["meta"]["cfg_source"],
            "cfg_risk": new["meta"]["cfg_risk"],
            "formula_contract": new["meta"]["formula_contract"],
            "probe_days": new["meta"]["probe_days"],
            "sample_meta": new["meta"]["sample_meta"],
            "sides": {
                "new": {"fundana_file": new["meta"]["fundana_file"],
                        "modules": new["meta"]["modules"]},
                "old": {"fundana_file": old["meta"]["fundana_file"],
                        "modules": old["meta"]["modules"]},
            },
            "module_diff": {
                name: {"new_sha16": new["meta"]["modules"][name]["sha16"],
                       "old_sha16": old["meta"]["modules"][name]["sha16"],
                       "same": new["meta"]["modules"][name]["sha16"]
                               == old["meta"]["modules"][name]["sha16"]}
                for name in new["meta"]["modules"]},
        },
        "sample": new["sample"],
        "summary": summary,
        "deltas": deltas,
        "event_observations": event_cmp,
        "counterexamples": ce,
        "counterexamples_split_only": ce_split_only,
        "cross_check": cross,
    }
    path = out_dir / "f94_shadow.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print("[combine] wrote %s" % path)
    print(json.dumps(summary, ensure_ascii=False, indent=1)[:4000])
    return payload


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("new", "old", "combine"), required=True)
    ap.add_argument("--as-of", default=AS_OF_DEFAULT)
    ap.add_argument("--max-funds", type=int, default=MAX_FUNDS_DEFAULT)
    ap.add_argument("--out-dir", default="/out")
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.mode == "combine":
        combine(out_dir)
    else:
        run_mode(args.mode, args.as_of, args.max_funds, out_dir)


if __name__ == "__main__":
    main()
