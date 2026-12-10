#!/usr/bin/env python3
"""Stage 6.1 隔离集成辅助脚本（只操作隔离卷内的库）。

子命令：
  state        输出库状态快照（schema/行数/发布/榜单/签名文件）
  failover     选 N 只当日无净值的基金，抓腾讯正式净值写入隔离库
  recompute    对指定代码重算指标（metrics.engine.compute_fund）
  rollback     删除 tx_jj 行（保留 raw 与 source_state），返回被删代码
  boards       输出最新成功 screen_run 的榜单成员与哈希

设计：所有输出为单行 JSON，便于宿主解析。禁止写生产卷。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.request

from fundana.config import load_config
from fundana import db


def conn_open():
    cfg = load_config()
    conn = db.connect(cfg)
    return cfg, conn


def table_exists(conn, name):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('table','view') AND name=?",
        (name,)).fetchone() is not None


def latest_screen(conn):
    row = conn.execute(
        "SELECT run_id, status, created_at FROM screen_run"
        " WHERE status IN ('done','success') ORDER BY created_at DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def board_snapshot(conn, run_id):
    if not run_id or not table_exists(conn, "screen_pick"):
        return {}
    out = {}
    for r in conn.execute(
            "SELECT board, COUNT(*) c FROM screen_pick WHERE run_id=? GROUP BY board"
            " ORDER BY board", (run_id,)):
        out[r["board"]] = r["c"]
    members = {}
    for r in conn.execute(
            "SELECT board, fcode FROM screen_pick WHERE run_id=? ORDER BY board, fcode",
            (run_id,)):
        members.setdefault(r["board"], []).append(r["fcode"])
    h = hashlib.sha256(json.dumps(members, sort_keys=True).encode()).hexdigest()
    return {"counts": out, "members": members, "sha256": h}


def cmd_state(args):
    cfg, conn = conn_open()
    tables = [r["name"] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    counts = {}
    for t in ("fund", "fund_nav_daily", "publication", "screen_run", "screen_pick",
              "metric_daily", "raw_object", "source_state"):
        if t in tables:
            counts[t] = conn.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
    schema = conn.execute("SELECT MAX(version) FROM schema_migration").fetchone()[0]
    pub = conn.execute(
        "SELECT publication_id, generation, created_at, status, revision_path"
        " FROM publication ORDER BY generation DESC LIMIT 1").fetchone()
    navmax = conn.execute("SELECT MAX(nav_date), COUNT(DISTINCT fcode) FROM fund_nav_daily"
                          " WHERE nav_date=(SELECT MAX(nav_date) FROM fund_nav_daily)").fetchone()
    run = latest_screen(conn)
    sig_path = cfg.get("paths", "state_dir", default="var/state") + "/publish_signature.json"
    try:
        with open(sig_path, "r", encoding="utf-8") as f:
            sig = json.load(f)
    except Exception as e:  # noqa: BLE001
        sig = {"_error": repr(e)}
    out = {
        "schema": schema,
        "tables": len(tables),
        "counts": counts,
        "publication": dict(pub) if pub else None,
        "publication_count": counts.get("publication"),
        "nav_max": {"date": navmax[0], "funds": navmax[1]} if navmax else None,
        "latest_screen": run,
        "boards": board_snapshot(conn, run["run_id"] if run else None),
        "screen_board_member_exists": table_exists(conn, "screen_board_member"),
        "signature_file": sig,
        "tx_jj_rows": conn.execute(
            "SELECT COUNT(*) FROM fund_nav_daily WHERE nav_source='tx_jj'").fetchone()[0],
    }
    print(json.dumps(out, ensure_ascii=False))


def cmd_boards(args):
    _, conn = conn_open()
    run = latest_screen(conn)
    out = {"run": run, "boards": board_snapshot(conn, run["run_id"] if run else None)}
    print(json.dumps(out, ensure_ascii=False))


def pick_codes(conn, as_of, limit):
    rows = conn.execute(
        "SELECT f.fcode FROM fund f"
        " WHERE f.identity_status='ok'"
        "   AND EXISTS(SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode AND n.nav_date<?)"
        "   AND NOT EXISTS(SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode AND n.nav_date=?)"
        " ORDER BY f.fcode LIMIT ?", (as_of, as_of, limit)).fetchall()
    return [r[0] for r in rows]


def http_get(url, timeout=15):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) fundana-iso61",
        "Referer": "https://fund.eastmoney.com/",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.headers.get("Content-Type"), resp.read()


def cmd_failover(args):
    from fundana.source6.parsers6 import parse_tx_jj
    cfg, conn = conn_open()
    codes = pick_codes(conn, args.date, args.limit * 50)
    rows, errors = [], []
    t0 = time.time()
    for code in codes:
        if len(rows) >= args.limit:
            break
        url = "https://qt.gtimg.cn/?q=jj%s" % code
        try:
            status, ctype, body = http_get(url)
        except Exception as e:  # noqa: BLE001
            errors.append({"fcode": code, "stage": "http", "error": repr(e)})
            continue
        if status != 200:
            errors.append({"fcode": code, "stage": "http", "status": status})
            continue
        try:
            obs_list = parse_tx_jj(body, code=code)
        except Exception as e:  # noqa: BLE001
            errors.append({"fcode": code, "stage": "parse", "error": repr(e)})
            continue
        if not obs_list:
            errors.append({"fcode": code, "stage": "parse", "error": "no observation",
                           "body_head": body[:120].decode("gb18030", "replace")})
            continue
        obs = obs_list[0]
        if obs.nav_date != args.date:
            errors.append({"fcode": code, "stage": "date", "nav_date": obs.nav_date})
            continue
        sha = db.put_raw(conn, cfg, body, url, status, ctype, "gb18030", origin="original")  # sha256(body)，溯源门禁按它核对
        conn.execute(
            "INSERT OR REPLACE INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav,"
            " growth_pct, nav_source, raw_sha256, revision_no)"
            " VALUES(?,?,?,?,?,?,?,0)",
            (code, obs.nav_date, obs.unit_nav, obs.acc_nav, obs.growth_pct,
             "tx_jj", sha))
        db.update_source_state(conn, "tx_jj", code, "ok", sha, None, True)
        rows.append({"fcode": code, "nav_date": obs.nav_date, "unit_nav": obs.unit_nav,
                     "acc_nav": obs.acc_nav, "raw_sha256": sha})
        conn.commit()
    out = {"date": args.date, "requested": args.limit, "candidates": len(codes),
           "codes": [r["fcode"] for r in rows], "written": len(rows), "rows": rows,
           "errors": errors,
           "elapsed_s": round(time.time() - t0, 3)}
    print(json.dumps(out, ensure_ascii=False))


def cmd_recompute(args):
    from fundana.metrics import engine
    cfg, conn = conn_open()
    codes = json.loads(args.codes) if args.codes else []
    t0 = time.time()
    ok, fail = [], []
    for code in codes:
        try:
            res = engine.compute_fund(conn, cfg, code, args.date)
            ok.append({"fcode": code, "result": res if isinstance(res, (int, str, dict)) else str(res)})
        except Exception as e:  # noqa: BLE001
            fail.append({"fcode": code, "error": repr(e)})
    conn.commit()
    print(json.dumps({"date": args.date, "computed": len(ok), "failed": fail,
                      "elapsed_s": round(time.time() - t0, 3),
                      "sample": ok[:3]}, ensure_ascii=False))


def cmd_rollback(args):
    cfg, conn = conn_open()
    codes = [r[0] for r in conn.execute(
        "SELECT fcode FROM fund_nav_daily WHERE nav_source='tx_jj' ORDER BY fcode")]
    n = conn.execute("DELETE FROM fund_nav_daily WHERE nav_source='tx_jj'").rowcount
    conn.commit()
    out = {"deleted_rows": n, "codes": codes,
           "remaining_tx_jj": conn.execute(
               "SELECT COUNT(*) FROM fund_nav_daily WHERE nav_source='tx_jj'").fetchone()[0],
           "raw_kept": conn.execute("SELECT COUNT(*) FROM raw_object").fetchone()[0],
           "source_state_kept": conn.execute(
               "SELECT COUNT(*) FROM source_state WHERE source_id='tx_jj'").fetchone()[0]}
    print(json.dumps(out, ensure_ascii=False))


def cmd_stages(args):
    _, conn = conn_open()
    run_id = args.run_id
    if not run_id:
        row = conn.execute(
            "SELECT run_id FROM run WHERE mode='daily' ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
        run_id = row[0] if row else None
    rows = conn.execute(
        "SELECT seq, stage, status, recorded_at, detail_json FROM run_stage"
        " WHERE run_id=? ORDER BY seq", (run_id,)).fetchall()
    stages = []
    for r in rows:
        try:
            d = json.loads(r["detail_json"]) if r["detail_json"] else {}
        except Exception:  # noqa: BLE001
            d = {"_raw": r["detail_json"]}
        stages.append({"seq": r["seq"], "stage": r["stage"], "status": r["status"],
                       "at": r["recorded_at"], "detail": d})
    run = conn.execute("SELECT run_id, mode, status, started_at, finished_at, notes"
                       " FROM run WHERE run_id=?", (run_id,)).fetchone()
    print(json.dumps({"run_id": run_id, "run": dict(run) if run else None,
                      "stages": stages}, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("state")
    sub.add_parser("boards")
    p = sub.add_parser("failover")
    p.add_argument("--date", required=True)
    p.add_argument("--limit", type=int, default=20)
    p = sub.add_parser("recompute")
    p.add_argument("--date", required=True)
    p.add_argument("--codes", required=True)
    sub.add_parser("rollback")
    p = sub.add_parser("stages")
    p.add_argument("--run-id", default=None)
    args = ap.parse_args()
    {"state": cmd_state, "boards": cmd_boards, "failover": cmd_failover,
     "recompute": cmd_recompute, "rollback": cmd_rollback,
     "stages": cmd_stages}[args.cmd](args)


if __name__ == "__main__":
    main()
