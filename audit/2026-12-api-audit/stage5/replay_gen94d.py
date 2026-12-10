"""第四次重跑：nav 已在库内，直接跑 check_daily，看 soft 是否被改判。"""
import json, sqlite3, sys
sys.path.insert(0, "/app")
db_path = sys.argv[1]
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
conn.execute("PRAGMA foreign_keys=ON")
from fundana.config import load_config
from fundana.validate import cross
cfg = load_config("/app")
BD = "2026-12-08"
conn.execute("DELETE FROM nav_cross_check WHERE business_date=?", (BD,))
conn.commit()
res = cross.check_daily(conn, BD, cfg, run_id="replay-d", nav_as_of="2026-12-07")
conn.commit()
summ = cross.summarize(conn, batch_id=res["batch_id"])
out = {"replay": {k: res.get(k) for k in ("batch_id","written","funds","pass","mismatch","soft",
        "date_shift_confirmed","date_shift_suspected","stale","undetermined")},
       "summary": {k: summ.get(k) for k in ("comparable","mismatch","soft","soft_ratio",
        "date_issue","nav_rows","date_ratio","by_date_class","legacy_rows")}}
print(json.dumps(out, ensure_ascii=False, indent=1))
