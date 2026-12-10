#!/usr/bin/env python
"""Stage 6.5 §12 第二轮：对已生成的 fast-consistent 备份做 verify / 错配注入 / 真实恢复并留证。"""
from __future__ import annotations
import json, os, sys, time
from pathlib import Path

sys.path.insert(0, "/src" if os.path.isdir("/src/fundana") else "/app")
from fundana import backup  # noqa: E402

GOOD = "/bk/20261210T091146-fast-consistent"
RES = "/out/backup_fast_result.json"


def main():
    out = {"started": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "dir": GOOD}
    man = json.loads((Path(GOOD) / "manifest.json").read_text(encoding="utf-8"))
    out["manifest"] = {"valid": man.get("valid"), "elapsed_s": man.get("elapsed_s"),
                       "total_bytes": man.get("total_bytes"),
                       "consistency": man.get("consistency"),
                       "db": {k: man["db"].get(k) for k in ("generation", "schema_version",
                                                           "quick_check", "funds", "nav_rows")},
                       "reports": {k: man["reports"].get(k) for k in
                                   ("generation", "consistent_with_db", "file_count", "pointer")},
                       "artifacts": [{a["name"]: a.get("bytes")} for a in man.get("artifacts", [])]}
    t = time.time()
    v = backup.verify(GOOD)
    out["verify"] = {"elapsed_s": round(time.time() - t, 1), "ok": v.get("ok"),
                     "problems": v.get("problems")}
    out["latest"] = os.path.basename(backup.latest("/bk") or "")

    orig = (Path(GOOD) / "manifest.json").read_text(encoding="utf-8")
    bad = json.loads(orig)
    bad.setdefault("reports", {})["generation"] = int(bad["db"]["generation"]) + 1
    bad["reports"]["consistent_with_db"] = False
    (Path(GOOD) / "manifest.json").write_text(json.dumps(bad, ensure_ascii=False, indent=1),
                                             encoding="utf-8")
    dv = backup.verify(GOOD)
    out["injected"] = {"verify_ok": dv.get("ok"), "problems": dv.get("problems"),
                       "latest": os.path.basename(backup.latest("/bk") or "")}
    try:
        rr = backup.restore(GOOD, "/rs_dirty", overwrite=True)
        out["injected"]["restore"] = {"ok": rr.get("ok"), "stage": rr.get("stage"),
                                      "problems": rr.get("problems")}
    except Exception as exc:  # noqa: BLE001
        out["injected"]["restore"] = {"error": "%s: %s" % (type(exc).__name__, exc)}
    (Path(GOOD) / "manifest.json").write_text(orig, encoding="utf-8")
    out["injected"]["manifest_restored_valid"] = json.loads(
        (Path(GOOD) / "manifest.json").read_text(encoding="utf-8")).get("valid")

    t = time.time()
    r = backup.restore(GOOD, "/rs2", overwrite=True)
    out["restore"] = {"elapsed_s": round(time.time() - t, 1),
                      **{k: r.get(k) for k in ("ok", "problems", "restore_s", "db_copy_s",
                                               "reports_extract_s", "state_extract_s",
                                               "recovery_point", "report_files", "startable")}}
    out["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    Path(RES).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1)[:2000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
