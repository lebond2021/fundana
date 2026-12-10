"""Stage 6 影子库：独立 sqlite，不碰生产库。

三张事实表 + 一张比对表：
  raw_object   原始响应（sha256 即身份，同一 sha 不重复存）
  nav_obs      观测（一条观测 = 一次响应 + 一个净值日；整行 REPLACE，避免 F-24）
  compare      与生产 canonical 的逐只比对结果
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime

from .contracts import NavObservation

SCHEMA = """
CREATE TABLE IF NOT EXISTS source_run (
  run_id TEXT PRIMARY KEY,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  label TEXT,
  planned INTEGER DEFAULT 0,
  fetched INTEGER DEFAULT 0,
  parsed INTEGER DEFAULT 0,
  failed INTEGER DEFAULT 0,
  note TEXT
);
CREATE TABLE IF NOT EXISTS raw_object (
  sha256 TEXT PRIMARY KEY,
  source_id TEXT NOT NULL,
  vendor TEXT,
  code TEXT,
  url TEXT,
  fetched_at TEXT,
  bytes INTEGER,
  path TEXT
);
CREATE TABLE IF NOT EXISTS nav_obs (
  code TEXT NOT NULL,
  vendor TEXT NOT NULL,
  nav_date TEXT NOT NULL,
  source_id TEXT NOT NULL,
  nav_kind TEXT NOT NULL DEFAULT 'unit_nav',
  unit_nav REAL,
  acc_nav REAL,
  gain_per REAL,
  growth_pct REAL,
  upstream_date TEXT,
  observed_at TEXT NOT NULL,
  raw_sha256 TEXT NOT NULL,
  parser_version TEXT NOT NULL,
  date_evidence TEXT NOT NULL,
  is_official INTEGER NOT NULL DEFAULT 0,
  is_refetch INTEGER NOT NULL DEFAULT 0,
  quality TEXT NOT NULL DEFAULT 'ok',
  share_class TEXT,
  name TEXT,
  note TEXT,
  run_id TEXT,
  PRIMARY KEY (code, vendor, nav_date)
);
CREATE INDEX IF NOT EXISTS idx_nav_obs_date ON nav_obs(nav_date);
CREATE TABLE IF NOT EXISTS compare (
  batch TEXT NOT NULL,
  code TEXT NOT NULL,
  canonical_date TEXT,
  canonical_nav REAL,
  shadow_vendor TEXT,
  shadow_date TEXT,
  shadow_nav REAL,
  diff_abs REAL,
  diff_rel REAL,
  verdict TEXT NOT NULL,
  detail TEXT,
  PRIMARY KEY (batch, code, shadow_vendor)
);
CREATE TABLE IF NOT EXISTS conflict (
  batch TEXT NOT NULL,
  code TEXT NOT NULL,
  nav_date TEXT NOT NULL,
  vendor_a TEXT, value_a REAL, raw_a TEXT,
  vendor_b TEXT, value_b REAL, raw_b TEXT,
  arbiter TEXT, arbiter_value REAL, arbiter_raw TEXT, arbiter_date TEXT,
  verdict TEXT,
  PRIMARY KEY (batch, code, nav_date, vendor_a, vendor_b)
);
-- EID 官方证据（Stage 6.2 §七.2）：只追加，永不 UPDATE。一次请求 = 一行，
-- 同一 (code,窗口,采集时刻) 重复跑不会覆盖上一次的响应身份。
CREATE TABLE IF NOT EXISTS eid_evidence (
  evidence_id TEXT PRIMARY KEY,
  code TEXT NOT NULL,
  window_start TEXT NOT NULL,
  window_end TEXT NOT NULL,
  observed_at TEXT NOT NULL,
  raw_sha256 TEXT NOT NULL,
  has_value INTEGER NOT NULL DEFAULT 0,
  rows INTEGER NOT NULL DEFAULT 0,
  values_json TEXT,
  channel TEXT NOT NULL,
  parser_version TEXT NOT NULL,
  source_id TEXT NOT NULL DEFAULT 'eid_fund',
  note TEXT
);
CREATE INDEX IF NOT EXISTS idx_eid_code ON eid_evidence(code, window_start, window_end);
"""


class ShadowStore:
    def __init__(self, path: str):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.path = path
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self):
        self.conn.close()

    # ---------------------------------------------------------------- 运行
    def begin_run(self, run_id: str, label: str = "", planned: int = 0,
                  started_at: str | None = None) -> str:
        self.conn.execute(
            "INSERT OR REPLACE INTO source_run(run_id,started_at,label,planned) VALUES(?,?,?,?)",
            (run_id, started_at or datetime.now().astimezone().isoformat(timespec="seconds"),
             label, planned))
        self.conn.commit()
        return run_id

    def finish_run(self, run_id: str, *, fetched=0, parsed=0, failed=0, note=None):
        self.conn.execute(
            "UPDATE source_run SET finished_at=?, fetched=?, parsed=?, failed=?, note=? "
            "WHERE run_id=?",
            (datetime.now().astimezone().isoformat(timespec="seconds"),
             fetched, parsed, failed, note, run_id))
        self.conn.commit()

    # ---------------------------------------------------------------- 原始响应
    def put_raw(self, sha: str, *, source_id: str, vendor: str, code: str, url: str,
                body: bytes, path: str | None = None, fetched_at: str | None = None):
        self.conn.execute(
            "INSERT OR IGNORE INTO raw_object(sha256,source_id,vendor,code,url,fetched_at,"
            "bytes,path) VALUES(?,?,?,?,?,?,?,?)",
            (sha, source_id, vendor, code, url,
             fetched_at or datetime.now().astimezone().isoformat(timespec="seconds"),
             len(body), path))
        self.conn.commit()

    # ---------------------------------------------------------------- 观测
    def put_obs(self, obs: NavObservation, run_id: str | None = None):
        """整行 REPLACE：同一 (code,vendor,nav_date) 的所有绑定字段一起写。

        这正是 F-24 的对策——绝不允许 UPDATE 只改 unit_nav 而留下旧 upstream_date/raw_sha256。
        """
        row = obs.row()
        self.conn.execute(
            "INSERT OR REPLACE INTO nav_obs(code,vendor,nav_date,source_id,nav_kind,unit_nav,"
            "acc_nav,gain_per,growth_pct,upstream_date,observed_at,raw_sha256,parser_version,"
            "date_evidence,is_official,is_refetch,quality,share_class,name,note,run_id) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (row["code"], row["vendor"], row["nav_date"], row["source_id"], row["nav_kind"],
             row["unit_nav"], row["acc_nav"], row["gain_per"], row["growth_pct"],
             row["upstream_date"], row["observed_at"], row["raw_sha256"],
             row["parser_version"], row["date_evidence"], row["is_official"],
             row["is_refetch"], row["quality"], row["share_class"], row["name"],
             row["note"], run_id))
        self.conn.commit()

    # ---------------------------------------------------------------- 官方证据
    def put_eid(self, *, code: str, window_start: str, window_end: str, observed_at: str,
                raw_sha256: str, rows: list[dict], channel: str, has_value: bool,
                source_id: str = "eid_fund", parser_version: str = "stage6-1",
                note: str | None = None) -> bool:
        """记一条 EID 证据；返回 True 表示新插入，False 表示同一证据已存在。

        channel: value（带净值，可做数值裁判）/ date_only（只披露了日期）/
                 no_record（窗口内无记录——**不等于已证明未披露**）。
        """
        eid = hashlib.sha256(("%s|%s|%s|%s" % (code, window_start, window_end,
                                              observed_at)).encode("utf-8")).hexdigest()
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO eid_evidence(evidence_id,code,window_start,window_end,"
            "observed_at,raw_sha256,has_value,rows,values_json,channel,parser_version,"
            "source_id,note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (eid, code, window_start, window_end, observed_at, raw_sha256,
             1 if has_value else 0, len(rows),
             json.dumps(rows, ensure_ascii=False, sort_keys=True),
             channel, parser_version, source_id, note))
        self.conn.commit()
        return cur.rowcount > 0

    def eid_for(self, code: str) -> list[sqlite3.Row]:
        return list(self.conn.execute(
            "SELECT * FROM eid_evidence WHERE code=? ORDER BY observed_at", (code,)))

    def obs_for(self, vendor: str, code: str) -> list[sqlite3.Row]:
        return list(self.conn.execute(
            "SELECT * FROM nav_obs WHERE vendor=? AND code=? ORDER BY nav_date", (vendor, code)))

    def latest_obs(self, vendor: str, code: str):
        return self.conn.execute(
            "SELECT * FROM nav_obs WHERE vendor=? AND code=? ORDER BY nav_date DESC LIMIT 1",
            (vendor, code)).fetchone()

    # ---------------------------------------------------------------- 比对
    def put_compare(self, batch: str, code: str, canonical, shadow, *, tolerance=5e-4):
        """canonical/shadow 均为 dict(nav_date, unit_nav) 或 None。"""
        if canonical is None and shadow is None:
            verdict, detail = "missing_both", None
        elif canonical is None:
            verdict, detail = "shadow_only", "生产无该只净值"
        elif shadow is None:
            verdict, detail = "shadow_missing", None
        else:
            c_nav, s_nav = canonical.get("unit_nav"), shadow.get("unit_nav")
            c_date, s_date = canonical.get("nav_date"), shadow.get("nav_date")
            if c_nav is None or s_nav is None:
                verdict, detail = "not_comparable", "货币基金或空值"
            elif c_date != s_date:
                verdict = "date_mismatch"
                detail = "canonical=%s shadow=%s" % (c_date, s_date)
            else:
                diff = abs(c_nav - s_nav)
                rel = diff / c_nav if c_nav else None
                verdict = "same_day_match" if diff <= tolerance else "same_day_mismatch"
                detail = None
                self.conn.execute(
                    "INSERT OR REPLACE INTO compare(batch,code,canonical_date,canonical_nav,"
                    "shadow_vendor,shadow_date,shadow_nav,diff_abs,diff_rel,verdict,detail) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (batch, code, c_date, c_nav, shadow.get("vendor"), s_date, s_nav,
                     diff, rel, verdict, detail))
                self.conn.commit()
                return verdict
        c_nav = (canonical or {}).get("unit_nav")
        s_nav = (shadow or {}).get("unit_nav")
        self.conn.execute(
            "INSERT OR REPLACE INTO compare(batch,code,canonical_date,canonical_nav,"
            "shadow_vendor,shadow_date,shadow_nav,diff_abs,diff_rel,verdict,detail) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (batch, code, (canonical or {}).get("nav_date"), c_nav,
             (shadow or {}).get("vendor"), (shadow or {}).get("nav_date"), s_nav,
             None, None, verdict, detail))
        self.conn.commit()
        return verdict

    def put_conflict(self, batch: str, code: str, nav_date: str, a: dict, b: dict,
                     arbiter: dict | None, verdict: str):
        self.conn.execute(
            "INSERT OR REPLACE INTO conflict(batch,code,nav_date,vendor_a,value_a,raw_a,"
            "vendor_b,value_b,raw_b,arbiter,arbiter_value,arbiter_raw,arbiter_date,verdict) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (batch, code, nav_date, a.get("vendor"), a.get("value"), a.get("raw_sha256"),
             b.get("vendor"), b.get("value"), b.get("raw_sha256"),
             (arbiter or {}).get("vendor"), (arbiter or {}).get("value"),
             (arbiter or {}).get("raw_sha256"), (arbiter or {}).get("nav_date"), verdict))
        self.conn.commit()

    def stats(self) -> dict:
        q = lambda sql, *a: [dict(r) for r in self.conn.execute(sql, a)]
        return {
            "runs": q("SELECT run_id,label,started_at,finished_at,fetched,parsed,failed,note "
                      "FROM source_run ORDER BY started_at"),
            "raw": q("SELECT vendor, COUNT(*) n, SUM(bytes) bytes FROM raw_object GROUP BY vendor"),
            "obs_by_vendor": q("SELECT vendor, COUNT(*) n, MIN(nav_date) d0, MAX(nav_date) d1, "
                               "COUNT(DISTINCT code) codes FROM nav_obs GROUP BY vendor"),
            "obs_by_evidence": q("SELECT vendor, date_evidence, is_official, COUNT(*) n "
                                 "FROM nav_obs GROUP BY vendor, date_evidence, is_official"),
            "compare": q("SELECT batch, shadow_vendor, verdict, COUNT(*) n FROM compare "
                         "GROUP BY batch, shadow_vendor, verdict ORDER BY batch, shadow_vendor"),
            "eid": q("SELECT channel, COUNT(*) n, COUNT(DISTINCT code) codes, "
                    "SUM(has_value) with_value FROM eid_evidence GROUP BY channel"),
            "conflict": q("SELECT batch, verdict, COUNT(*) n FROM conflict GROUP BY batch, verdict"),
        }
