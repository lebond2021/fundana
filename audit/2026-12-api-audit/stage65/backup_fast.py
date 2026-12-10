#!/usr/bin/env python
"""Stage 6.5 §12：真实规模备份一致/错配检测/恢复（体积卷，避开宿主 bind 10MB/s）。"""
from __future__ import annotations
import json, os, shutil, sys, time
from pathlib import Path

sys.path.insert(0, "/src" if os.path.isdir("/src/fundana") else "/app")
from fundana import backup, config as config_mod  # noqa: E402

ROOT = Path("/work/root2")
BK = "/bk"
RS = "/rs"
RES = "/out/backup_fast_result.json"


def mkroot():
    if ROOT.exists():
        shutil.rmtree(ROOT)
    (ROOT / "var" / "db").mkdir(parents=True)
    shutil.copytree("/app/config", ROOT / "config")
    os.symlink("/v2/db/fundana.db", ROOT / "var" / "db" / "fundana.db")
    os.symlink("/r", ROOT / "reports")
    return ROOT


def main():
    out = {"started": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    cfg = config_mod.load_config(str(mkroot()))
    t0 = time.time()
    res = backup.create(cfg, BK, label="fast-consistent", include_reports=True, prune=False)
    out["create"] = {"elapsed_s": round(time.time() - t0, 1), "valid": res.get("valid"),
                     "dir": os.path.basename(res.get("out_dir") or res.get("dir") or ""),
                     "total_bytes": (res.get("manifest") or {}).get("total_bytes"),
                     "db": {k: (res.get("manifest") or {}).get("db", {}).get(k)
                            for k in ("generation", "schema_version", "quick_check", "funds", "nav_rows")},
                     "reports": {k: (res.get("manifest") or {}).get("reports", {}).get(k)
                                 for k in ("generation", "consistent_with_db", "pointer")}}
    dirs = sorted([p for p in Path(BK).iterdir() if p.is_dir()])
    good = str(dirs[-1])
    out["dir"] = good
    t1 = time.time()
    v = backup.verify(good)
    out["verify"] = {"elapsed_s": round(time.time() - t1, 1), "ok": v.get("ok"),
                     "problems": v.get("problems")}
    out["latest"] = os.path.basename(backup.latest(BK) or "")

    # 错配注入（确定性）：让产物代次比库快照新 1
    man_path = Path(good) / "manifest.json"
    orig = man_path.read_text(encoding="utf-8")
    man = json.loads(orig)
    man.setdefault("reports", {})["generation"] = int((man.get("db") or {}).get("generation") or 0) + 1
    man["reports"]["consistent_with_db"] = False
    man_path.write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    dirty = backup.verify(good)
    out["injected_verify"] = {"ok": dirty.get("ok"), "problems": dirty.get("problems")}
    out["latest_after_injection"] = os.path.basename(backup.latest(BK) or "")
    try:
        rr = backup.restore(good, "/rs_dirty", overwrite=True)
        out["injected_restore"] = {"ok": rr.get("ok"), "stage": rr.get("stage"),
                                   "problems": rr.get("problems")}
    except Exception as exc:  # noqa: BLE001
        out["injected_restore"] = {"error": "%s: %s" % (type(exc).__name__, exc)}
    man_path.write_text(orig, encoding="utf-8")
    out["manifest_restored"] = json.loads((Path(good) / "manifest.json").read_text(encoding="utf-8"))["valid"]

    # 真实恢复
    t2 = time.time()
    r = backup.restore(good, RS, overwrite=True)
    out["restore"] = {"elapsed_s": round(time.time() - t2, 1), **{k: r.get(k) for k in
                      ("ok", "stage", "problems", "restore_s", "db_copy_s", "reports_extract_s",
                       "recovery_point", "report_files", "startable")}}
    out["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    Path(RES).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1)[:2500])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
