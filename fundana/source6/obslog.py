"""Stage 6.1 §九：观测不可变身份 + 最新视图分离（在影子库内实现，不动生产表）。

设计要点（对应指令逐条）：
  ① 原始观测有不可变身份：nav_obs_v2 主键 obs_id = sha256(来源+代码+净值日+数值+
     上游日期+原始响应 sha+采集时刻+解析版本)，同一内容重取得到同一 obs_id，
     内容变了就是新行，绝不覆盖。
  ② 同供应商同一天多次采集可追溯：按 (source_id, code, nav_date) 查 revisions()。
  ③ 最新观测与历史记录分离：nav_obs 仍是"每 (code,vendor,nav_date) 一行"的最新
     视图（现有读端不变），nav_obs_v2 是只增不改的日志，nav_obs_latest 视图给出
     每个 (source_id, code, nav_date) 的最后一行。
  ④ 同一 vendor 不同 source_id 不互相吞证据：视图与 revisions 都按 source_id 分组。
  ⑤ raw 按 sha256 去重，但每次请求都写一行 fetch_event（见 record_fetch）。
  ⑨⑪ 数值以十进制字符串存储（TEXT），比较用 Decimal；NaN/Infinity/非正数一律拒绝。
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
from decimal import Decimal, InvalidOperation

from .contracts import NavObservation, now_iso, sha256_hex

V2_SCHEMA = """
CREATE TABLE IF NOT EXISTS nav_obs_v2 (
  obs_id TEXT PRIMARY KEY,
  batch_id TEXT,
  run_id TEXT,
  source_id TEXT NOT NULL,
  vendor TEXT NOT NULL,
  code TEXT NOT NULL,
  nav_date TEXT NOT NULL,
  nav_kind TEXT NOT NULL DEFAULT 'unit_nav',
  value_kind TEXT NOT NULL DEFAULT 'official_nav',
  unit_nav TEXT,
  acc_nav TEXT,
  gain_per TEXT,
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
  first_seen_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_obs_v2_key ON nav_obs_v2(source_id, code, nav_date);
CREATE INDEX IF NOT EXISTS idx_obs_v2_code ON nav_obs_v2(code, nav_date);
CREATE TABLE IF NOT EXISTS fetch_event (
  event_id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT,
  batch_id TEXT,
  source_id TEXT NOT NULL,
  code TEXT,
  url TEXT,
  at TEXT NOT NULL,
  http_status INTEGER,
  bytes INTEGER,
  raw_sha256 TEXT,
  outcome TEXT,
  note TEXT
);
CREATE INDEX IF NOT EXISTS idx_fetch_event_src ON fetch_event(source_id, at);
DROP VIEW IF EXISTS nav_obs_latest;
CREATE VIEW nav_obs_latest AS
  SELECT v.* FROM nav_obs_v2 v
  JOIN (SELECT obs_id, MAX(rowid) AS last_rowid FROM nav_obs_v2
        GROUP BY source_id, code, nav_date) k ON k.obs_id = v.obs_id;
"""


def _dec(value, *, field: str = "value", positive: bool = False):
    """严格的十进制转换：拒绝 NaN/Infinity/空串/非法格式。"""
    if value is None or value == "":
        return None
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("%s 非法数值: %r" % (field, value))
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("%s 非法数值: %r" % (field, value)) from exc
    if not d.is_finite():
        raise ValueError("%s 非法数值: %r" % (field, value))
    if positive and d <= 0:
        raise ValueError("%s 必须为正: %r" % (field, value))
    return d


def _s(value) -> str | None:
    d = _dec(value)
    return None if d is None else format(d.normalize(), "f")


def obs_identity(obs: NavObservation) -> str:
    """观测身份：内容相同则同 id，内容变了就是新观测（可追溯 revision）。"""
    payload = "|".join(str(x) for x in (
        obs.source_id, obs.code, obs.nav_date, obs.nav_kind,
        _s(obs.unit_nav), _s(obs.acc_nav), _s(obs.gain_per),
        obs.upstream_date, obs.raw_sha256, obs.parser_version,
        obs.is_official, obs.is_refetch))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class ObsLog:
    """在既有 ShadowStore 之上挂不可变观测日志（同一 sqlite 文件）。"""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.conn.executescript(V2_SCHEMA)
        self.conn.commit()

    # ---------------------------------------------------------------- 写
    def record_fetch(self, *, source_id: str, code=None, url=None, at=None,
                     http_status=None, nbytes=None, raw_sha256=None,
                     outcome="ok", run_id=None, batch_id=None, note=None) -> int:
        """每次请求都写一行（即使 raw 内容与上次相同），这样重取不覆盖采集身份。"""
        cur = self.conn.execute(
            "INSERT INTO fetch_event(run_id,batch_id,source_id,code,url,at,http_status,"
            " bytes,raw_sha256,outcome,note) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, batch_id, source_id, code, url, at or now_iso(), http_status,
             nbytes, raw_sha256, outcome, note))
        self.conn.commit()
        return int(cur.lastrowid)

    def append(self, obs: NavObservation, *, run_id=None, batch_id=None,
               note: str | None = None) -> dict:
        """追加一条观测。返回 {obs_id, inserted, revision_of}。"""
        for field in ("unit_nav", "acc_nav", "gain_per"):
            _dec(getattr(obs, field), field=field,
                 positive=(field == "unit_nav" and obs.nav_kind == "unit_nav"))
        obs_id = obs_identity(obs)
        prev = self.conn.execute(
            "SELECT obs_id FROM nav_obs_v2 WHERE source_id=? AND code=? AND nav_date=?"
            " ORDER BY rowid DESC LIMIT 1",
            (obs.source_id, obs.code, obs.nav_date)).fetchone()
        updated = self.conn.execute(
            "INSERT OR IGNORE INTO nav_obs_v2(obs_id,batch_id,run_id,source_id,vendor,"
            " code,nav_date,nav_kind,value_kind,unit_nav,acc_nav,gain_per,growth_pct,"
            " upstream_date,observed_at,raw_sha256,parser_version,date_evidence,"
            " is_official,is_refetch,quality,share_class,name,note,first_seen_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (obs_id, batch_id, run_id, obs.source_id, obs.vendor, obs.code, obs.nav_date,
             obs.nav_kind, getattr(obs, "value_kind", "official_nav"),
             _s(obs.unit_nav), _s(obs.acc_nav), _s(obs.gain_per), obs.growth_pct,
             obs.upstream_date, obs.observed_at, obs.raw_sha256, obs.parser_version,
             obs.date_evidence, 1 if obs.is_official else 0,
             1 if obs.is_refetch else 0, obs.quality, obs.share_class, obs.name,
             note, now_iso())).rowcount
        self.conn.commit()
        return {"obs_id": obs_id, "inserted": bool(updated),
                "revision_of": (prev["obs_id"] if prev and prev["obs_id"] != obs_id else None)}

    # ---------------------------------------------------------------- 读
    def latest(self, source_id: str, code: str, nav_date: str | None = None) -> dict | None:
        sql = ("SELECT * FROM nav_obs_latest WHERE source_id=? AND code=?")
        args: list = [source_id, code]
        if nav_date:
            sql += " AND nav_date=?"
            args.append(nav_date)
        sql += " ORDER BY nav_date DESC LIMIT 1"
        row = self.conn.execute(sql, tuple(args)).fetchone()
        return dict(row) if row else None

    def versions(self, source_id: str, code: str, nav_date: str) -> int:
        return int(self.conn.execute(
            "SELECT COUNT(*) FROM nav_obs_v2 WHERE source_id=? AND code=? AND nav_date=?",
            (source_id, code, nav_date)).fetchone()[0])

    def latest_by_vendor(self, vendor: str, code: str) -> list[dict]:
        """同一 vendor 的多个 source_id 各自保留一行，不互相覆盖。"""
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM nav_obs_latest WHERE vendor=? AND code=?"
            " ORDER BY source_id, nav_date", (vendor, code))]

    def compare_dec(self, source_id: str, code: str, nav_date: str,
                    canonical, *, tolerance=Decimal("0.0005")) -> str:
        """十进制比较，返回 same_day_match / same_day_mismatch / no_obs / invalid。"""
        row = self.latest(source_id, code, nav_date)
        if not row:
            return "no_obs"
        try:
            a = _dec(row["unit_nav"], field="unit_nav")
            b = _dec(canonical, field="canonical", positive=True)
        except ValueError:
            return "invalid"
        if a is None or b is None:
            return "invalid"
        if row["nav_date"] != str(nav_date)[:10]:
            return "date_mismatch"
        return "same_day_match" if abs(a - b) <= tolerance else "same_day_mismatch"
