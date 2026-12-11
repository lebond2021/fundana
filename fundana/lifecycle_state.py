"""生命周期 / 披露义务 / 数据可用性三态分离（Stage 6.11 §7.2）。

与 `fundana.lifecycle`（清盘/合并公告状态机 + as-of 宇宙）分工：那个模块管"公告说了什么"，
本模块管"今天该怎么认定"，只读库内证据，不联网、不推断。

三个状态各自回答一个问题，任何一格都不能由另一格反推：

* lifecycle_state：这只基金**法律上是否存续且已生效**（NOT_EFFECTIVE / ACTIVE / TERMINATED / UNKNOWN）；
* disclosure_state：按合同披露频率，今天**是否到了应披露时点**（DUE / NOT_DUE / UNKNOWN）；
* availability_state：我们**能不能从渠道拿到净值**（AVAILABLE / NO_VENDOR_NAV_SERIES / SOURCE_FAILURE / NOT_CHECKED / CONFLICT）。

历史教训：2027-01-07 集中到期那批基金，曾经用"三个渠道都查不到净值"直接推断
"不需要披露"，于是把它们从到期分母里删掉、门禁轻松通过。那是把 availability 当成了
disclosure——本模块禁止这种推断：查不到净值只能写 NO_VENDOR_NAV_SERIES。
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta
from typing import Any

WEEKLY = 7
MONTHLY = 30
QUARTERLY = 91
STALE_TERMINATION_DAYS = 365 * 2      # 只有两年无净值且渠道确认无序列，才允许标 TERMINATED


def _freq_days(v: Any) -> int | None:
    try:
        d = int(v)
    except (TypeError, ValueError):
        return None
    return d if d > 0 else None


def classify(conn: sqlite3.Connection, as_of: str, *, grace_days: int = 7,
             codes: list[str] | None = None) -> dict[str, Any]:
    """按库内既有证据给出三态分类；不联网、不推断、不删基金。"""
    as_of_d = date.fromisoformat(as_of)
    sql = ("SELECT f.fcode, f.estab_date, m.obs_freq_days, m.start_date,"
           " m.end_date, m.n_obs FROM fund f"
           " LEFT JOIN fund_metric m ON m.fcode=f.fcode AND m.period_days=365")
    if codes:
        sql = sql.replace("SELECT", "SELECT", 1) + " WHERE f.fcode IN (%s)" % ",".join("?" * len(codes))
    rows = list(conn.execute(sql, tuple(codes or ())))
    navs = {r[0]: (r[1], r[2]) for r in conn.execute(
        "SELECT fcode, MIN(nav_date), MAX(nav_date) FROM fund_nav_daily GROUP BY fcode")}
    # Stage 6.14 §5.3（D-85 A）：fund.estab_date 由目录/排名源写入，jbgk 档案里的成立日
    # 从未回填。结果是一批"目录没带成立日、jbgk 明明有"的基金被判成 UNKNOWN/NOT_CHECKED，
    # 无法区分"新基金还没披露"与"我们没查过"。这里只在 fund.estab_date 缺失时用 jbgk 兜底，
    # 不覆盖已有值，也不改变 due 口径（无净值序列的基金仍不进到期分母）。
    jbgk_estab: dict[str, str] = {}
    try:
        for code, estab in conn.execute(
                "SELECT p.code, p.estab_date FROM src_jbgk_profile p JOIN ("
                " SELECT code, MAX(business_date) AS d FROM src_jbgk_profile"
                " WHERE estab_date IS NOT NULL AND estab_date<>'' GROUP BY code) t"
                " ON t.code=p.code AND t.d=p.business_date"):
            v = (estab or "").strip()[:10]
            if v:
                jbgk_estab[code] = v
    except sqlite3.Error:                     # 老库没有 jbgk 档案表：保持原判
        jbgk_estab = {}
    # 既有 fund_lifecycle：CRSC/EID 清算公告解析结果（status='liquidated'）
    try:
        liq = {r[0]: {"effective_date": r[1], "source": r[2]} for r in conn.execute(
            "SELECT fcode, effective_date, source FROM fund_lifecycle WHERE status='liquidated'")}
    except sqlite3.Error:
        liq = {}
    out: dict[str, int] = {}
    detail: list[dict[str, Any]] = []
    for r in rows:
        fcode = r[0]
        estab = (r[1] or "").strip()[:10] or jbgk_estab.get(fcode)
        if estab and not (r[1] or "").strip():
            estab_source = "src_jbgk_profile"
        else:
            estab_source = "fund.estab_date"
        freq = _freq_days(r[2])
        first_nav = (r[3] or "").strip()[:10] or None
        last_nav = (r[4] or "").strip()[:10] or None
        points = r[5] or 0
        if fcode in navs:                       # 真实净值序列优先于指标窗口
            first_nav, last_nav = navs[fcode][0], navs[fcode][1]
        ev: dict[str, Any] = {"estab_date": estab, "estab_source": estab_source,
                              "first_nav_date": first_nav,
                              "last_nav_date": last_nav, "obs_freq_days": freq,
                              "nav_points": points}
        # lifecycle（既有 fund_lifecycle 里的清算公告是强证据，优先采信）
        liquidated = liq.get(fcode)
        if liquidated:
            lifecycle = "TERMINATED"
            ev["liquidation_source"] = liquidated["source"]
            ev["liquidation_effective"] = liquidated["effective_date"]
        elif estab and date.fromisoformat(estab) > as_of_d:
            lifecycle = "NOT_EFFECTIVE"
        elif estab and first_nav:
            life_ok = True
            if last_nav:
                gap = (as_of_d - date.fromisoformat(last_nav)).days
                life_ok = gap <= STALE_TERMINATION_DAYS
                ev["staleness_days"] = gap
            lifecycle = "ACTIVE" if life_ok else "TERMINATED"
        elif estab and not first_nav:
            lifecycle = "UNKNOWN"          # 已成立但从未见净值：不能断言存续，也不能断言终止
            ev["note"] = "established_without_any_nav"
        else:
            lifecycle = "UNKNOWN"
            ev["note"] = "no_establishment_date"
        # availability
        if first_nav:
            availability = "AVAILABLE"
        elif estab:
            availability = "NO_VENDOR_NAV_SERIES"
        else:
            availability = "NOT_CHECKED"
        # disclosure：按披露频率算"应披露日"，再看到期日是否有净值
        if lifecycle == "NOT_EFFECTIVE":
            disclosure = "NOT_DUE"
        elif lifecycle == "TERMINATED":
            disclosure = "NOT_DUE"
        elif lifecycle == "UNKNOWN":
            disclosure = "UNKNOWN"
        else:
            if freq:
                due_from = (date.fromisoformat(last_nav) + timedelta(days=freq)) if last_nav else as_of_d
                disclosure = "DUE" if (as_of_d - due_from).days > grace_days else "NOT_DUE"
                ev["due_from"] = due_from.isoformat()
            else:
                disclosure = "UNKNOWN"
        ev["availability_source"] = "fund_nav_daily"
        conn.execute(
            "INSERT INTO fund_lifecycle_state(fcode, lifecycle_state, disclosure_state,"
            " availability_state, estab_date, first_nav_date, last_nav_date, obs_freq_days,"
            " evidence, checked_at) VALUES(?,?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(fcode) DO UPDATE SET lifecycle_state=excluded.lifecycle_state,"
            " disclosure_state=excluded.disclosure_state, availability_state=excluded.availability_state,"
            " estab_date=excluded.estab_date, first_nav_date=excluded.first_nav_date,"
            " last_nav_date=excluded.last_nav_date, obs_freq_days=excluded.obs_freq_days,"
            " evidence=excluded.evidence, checked_at=excluded.checked_at",
            (fcode, lifecycle, disclosure, availability, estab, first_nav, last_nav, freq,
             json.dumps(ev, ensure_ascii=False), as_of))
        key = "%s/%s/%s" % (lifecycle, disclosure, availability)
        out[key] = out.get(key, 0) + 1
        detail.append({"fcode": fcode, "lifecycle": lifecycle, "disclosure": disclosure,
                       "availability": availability})
    return {"as_of": as_of, "funds": len(rows), "counts": out, "detail": detail}


def maturing_unknown(conn: sqlite3.Connection, as_of: str, *, horizon_days: int = 27
                     ) -> list[dict[str, Any]]:
    """把"将要到期但生命周期未知"的基金逐只列出，供人工复核（不自动改分母）。"""
    as_of_d = date.fromisoformat(as_of)
    rows = list(conn.execute(
        "SELECT l.fcode, l.lifecycle_state, l.disclosure_state, l.availability_state, l.evidence"
        " FROM fund_lifecycle_state l WHERE l.lifecycle_state='UNKNOWN'"))
    out = []
    for r in rows:
        ev = json.loads(r[4] or "{}")
        estab = ev.get("estab_date")
        if estab:
            try:
                if abs((date.fromisoformat(estab) - as_of_d).days) <= 400:
                    out.append(dict(zip(("fcode", "lifecycle", "disclosure", "availability", "evidence"),
                                        (r[0], r[1], r[2], r[3], ev))))
            except ValueError:
                continue
    return out