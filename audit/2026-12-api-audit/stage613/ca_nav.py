#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""ca_nav.py — 只读访问容器内 fundana.db，提供分红除息日前后的净值窗口。

约束：只读。使用 sqlite3 URI mode=ro，容器内执行
    docker exec -i fundana-api python -
绝不写库、不改 fundana/ 代码。

对外接口：
    nav_window(fcode, ex_date) -> dict
        {available, prev:{nav_date,unit_nav,acc_nav}, post:{...}, note}
    nav_rows(fcodes, start, end) -> {fcode: [rows...]}
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

CONTAINER = "fundana-api"
DB_URI = "file:/app/var/db/fundana.db?mode=ro"
HOST_DB = Path(__file__).resolve().parents[4] / "var" / "db" / "fundana.db"

_HEADER = "import json, sqlite3\nPAYLOAD = "

_BODY = r'''
con = sqlite3.connect(PAYLOAD["uri"], uri=True)
con.row_factory = sqlite3.Row
out = {}
for c in PAYLOAD["codes"]:
    rows = con.execute(
        "SELECT nav_date, unit_nav, acc_nav, nav_source, growth_pct FROM fund_nav_daily"
        " WHERE fcode=? AND nav_date BETWEEN ? AND ? ORDER BY nav_date",
        (c, PAYLOAD["start"], PAYLOAD["end"])).fetchall()
    out[c] = [dict(r) for r in rows]
print(json.dumps(out, ensure_ascii=False))
'''


def _run_in_container(codes, start, end):
    payload = {"uri": DB_URI, "codes": list(codes), "start": start, "end": end}
    script = _HEADER + json.dumps(payload) + _BODY
    p = subprocess.run(["docker", "exec", "-i", CONTAINER, "python", "-"],
                       input=script.encode("utf-8"), capture_output=True)
    if p.returncode != 0:
        raise RuntimeError("docker exec failed: %s" % p.stderr.decode("utf-8", "replace")[:400])
    txt = p.stdout.decode("utf-8", "replace").strip()
    if not txt:
        raise RuntimeError("docker exec returned empty output")
    return json.loads(txt)


def _run_on_host(codes, start, end):
    import sqlite3
    con = sqlite3.connect(str(HOST_DB), uri=False)
    con.row_factory = sqlite3.Row
    out = {}
    for c in codes:
        rows = con.execute(
            "SELECT nav_date, unit_nav, acc_nav, nav_source, growth_pct FROM fund_nav_daily"
            " WHERE fcode=? AND nav_date BETWEEN ? AND ? ORDER BY nav_date",
            (c, start, end)).fetchall()
        out[c] = [dict(r) for r in rows]
    return out


def nav_rows(codes, start, end):
    """返回 {fcode: [{nav_date, unit_nav, acc_nav, nav_source}, ...]}（升序）。"""
    try:
        return _run_in_container(codes, start, end)
    except Exception as exc:  # docker 不可用时退回宿主机只读文件
        sys.stderr.write("[ca_nav] docker 不可用，回退宿主库: %s\n" % exc)
        return _run_on_host(codes, start, end)


def _d(s):
    return str(s) if s else None


def nav_window(fcode, ex_date, span_days=20):
    """取除息日前最后一个净值日与除息日（或之后第一个）净值日。"""
    from datetime import date, timedelta
    d0 = date.fromisoformat(ex_date)
    start = (d0 - timedelta(days=span_days)).isoformat()
    end = (d0 + timedelta(days=span_days)).isoformat()
    rows = nav_rows([fcode], start, end).get(fcode, [])
    prev = None
    post = None
    for r in rows:
        if r["nav_date"] < ex_date:
            prev = r
        elif post is None and r["nav_date"] >= ex_date:
            post = r
    if prev is None or post is None:
        return {"available": False, "prev": prev, "post": post,
                "note": "除息日前后净值窗口不足（prev=%s post=%s）"
                        % (_d(prev and prev["nav_date"]), _d(post and post["nav_date"]))}
    return {"available": True, "prev": prev, "post": post, "note": ""}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("fcode")
    ap.add_argument("ex_date")
    a = ap.parse_args()
    print(json.dumps(nav_window(a.fcode, a.ex_date), ensure_ascii=False, indent=1))
