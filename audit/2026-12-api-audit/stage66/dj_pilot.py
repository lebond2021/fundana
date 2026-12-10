
import json, os, traceback
from fundana import config as cfgmod, db, navfusion
from fundana.fetch.http import Fetcher

cfg = cfgmod.load_config()
conn = db.connect(cfg)
out = {"cfg_root": str(cfg.root), "raw_dir": str(cfg.raw_dir)}
fetcher = Fetcher(cfg, conn, "stage66-dj-pilot")

rows = conn.execute(
    "SELECT fcode FROM fund_nav_daily WHERE nav_date='2026-12-08'"
    " AND fcode NOT IN (SELECT fcode FROM fund_nav_daily WHERE nav_date='2026-12-09')"
    " ORDER BY fcode LIMIT 4").fetchall()
codes = [r["fcode"] for r in rows]
out["candidates"] = codes
try:
    st = navfusion.fuse(conn, cfg, fetcher, codes, as_of="2026-12-09",
                        source="dj_nav", note="stage66 dj pilot")
    out["fuse"] = {k: st[k] for k in ("source","codes","inserted","skipped_existing",
                                      "skipped_future","skipped_invalid","conflicts",
                                      "pages","raw_missing")}
    shas = [r[0] for r in conn.execute(
        "SELECT DISTINCT raw_sha256 FROM fund_nav_daily WHERE nav_source='dj_nav'")]
    out["raw_file_level"] = navfusion.raw_evidence(conn, cfg, shas)
    out["dj_rows"] = conn.execute(
        "SELECT COUNT(*) FROM fund_nav_daily WHERE nav_source='dj_nav'").fetchone()[0]
    out["dj_codes"] = [r[0] for r in conn.execute(
        "SELECT DISTINCT fcode FROM fund_nav_daily WHERE nav_source='dj_nav' ORDER BY fcode")]
except Exception:
    out["fuse_error"] = traceback.format_exc()[-800:]

with open("/s/dj_pilot_result.json", "w", encoding="utf-8") as fh:
    json.dump(out, fh, ensure_ascii=False, indent=1)
print(json.dumps({k: out[k] for k in out if k != "raw_file_level"}, ensure_ascii=False)[:600])
print("raw_ok", out.get("raw_file_level", {}).get("ok"),
      "hash_ok", out.get("raw_file_level", {}).get("hash_ok"),
      "files", out.get("raw_file_level", {}).get("files_found"))
