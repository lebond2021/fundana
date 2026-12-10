"""复现 check_daily 的 alt_hits 查询，定位为什么零命中。"""
import json, sqlite3, sys
sys.path.insert(0, "/app")
conn = sqlite3.connect(sys.argv[1])
conn.row_factory = sqlite3.Row
from fundana.config import load_config
from fundana.validate import cross
from fundana import fundtypes
from fundana import db as db_mod
BD = "2026-12-08"
cfg = load_config("/app")
clause, tparams = fundtypes.where(cfg=cfg, column="f.type_group")
rows = conn.execute(
    "SELECT s.code, s.unit_nav AS a_nav, s.nav_date_md FROM src_snapshot_status s"
    " JOIN fund f ON f.fcode = s.code AND " + clause +
    " WHERE s.business_date = ?", (*tparams, BD)).fetchall()
out = {"selected_rows": len(rows)}
snap = {r["code"]: cross._snap_date(r["nav_date_md"], BD) for r in rows}
out["with_date"] = sum(1 for v in snap.values() if v)
out["with_nav"] = sum(1 for r in rows if r["a_nav"] is not None)
conn.execute("CREATE TEMP TABLE IF NOT EXISTS _a(fcode TEXT PRIMARY KEY, snap_date TEXT, a_nav REAL)")
conn.execute("DELETE FROM _a")
conn.executemany("INSERT OR REPLACE INTO _a(fcode, snap_date, a_nav) VALUES(?,?,?)",
                 [(r["code"], snap[r["code"]].isoformat(), r["a_nav"])
                  for r in rows if snap.get(r["code"]) and r["a_nav"] is not None])
out["a_rows"] = conn.execute("SELECT COUNT(*) FROM _a").fetchone()[0]
hits = conn.execute("SELECT a.fcode, n.nav_date FROM _a a JOIN fund_nav_daily n"
                    " ON n.fcode=a.fcode AND n.unit_nav=a.a_nav"
                    " WHERE n.nav_date <> a.snap_date").fetchall()
out["alt_hits"] = len(hits)
out["alt_sample"] = [dict(h) for h in hits[:5]]
out["sqlite_version"] = sqlite3.sqlite_version
# 直接测 000003：命中 12-07 与否（只取同值行）
out["direct_000003"] = [dict(r) for r in conn.execute(
    "SELECT a.a_nav, a.snap_date, n.nav_date, n.unit_nav FROM _a a JOIN fund_nav_daily n"
    " ON n.fcode=a.fcode AND n.unit_nav=a.a_nav"
    " WHERE a.fcode='000003' AND n.nav_date >= '2026-11-01'")]
out["direct_000003_all_dates_same_value"] = conn.execute(
    "SELECT COUNT(*) FROM _a a JOIN fund_nav_daily n ON n.fcode=a.fcode AND n.unit_nav=a.a_nav"
    " WHERE a.fcode='000003'").fetchone()[0]
print(json.dumps(out, ensure_ascii=False, indent=1))
