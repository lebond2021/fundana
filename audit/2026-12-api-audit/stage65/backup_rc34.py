#!/usr/bin/env python
"""Stage 6.5 §12 复证：用最终候选镜像内的代码（不挂工作树）跑 verify / 错配注入 / 真实恢复。

GOOD = 20261210T091146-fast-consistent（由工作树 patched 代码经 rc32 运行时生成）。
本脚本不带 /src 挂载，sys.path 只用镜像 /app，因此证据归属最终候选镜像。
"""
from __future__ import annotations
import json, os, shutil, time
from pathlib import Path

from fundana import backup

GOOD = "/bk/20261210T091146-fast-consistent"
RES = "/out/backup_rc34_result.json"


def main():
    out = {"candidate": os.environ.get("FUNDANA_IMAGE", "unknown"),
           "code_root": "/app", "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    t = time.time()
    v = backup.verify(GOOD)
    out["verify"] = {"elapsed_s": round(time.time() - t, 1), "ok": v.get("ok"),
                     "problems": v.get("problems")}
    man_path = Path(GOOD) / "manifest.json"
    bak = man_path.read_text(encoding="utf-8")
    man = json.loads(bak)
    dbgen = int(man["db"]["generation"])
    man["reports"]["generation"] = dbgen + 1
    man_path.write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        v2 = backup.verify(GOOD)
        out["injection"] = {"ok": v2.get("ok"), "problems": v2.get("problems")}
        r_bad = backup.restore(GOOD, "/rs3-bad")
        out["restore_rejected"] = {"ok": r_bad.get("ok"), "stage": r_bad.get("stage"),
                                   "problems": r_bad.get("problems")}
        out["valid_flag_after_injection"] = backup.is_valid(GOOD)
    finally:
        man_path.write_text(bak, encoding="utf-8")
    out["valid_flag_restored"] = backup.is_valid(GOOD)

    t = time.time()
    r = backup.restore(GOOD, "/rs3")
    out["restore"] = {"elapsed_s": round(time.time() - t, 1), "ok": r.get("ok"),
                      "db_copy_s": r.get("db_copy_s"),
                      "reports_extract_s": r.get("reports_extract_s"),
                      "report_files": r.get("report_files"),
                      "problems": r.get("problems"),
                      "recovery_point": r.get("recovery_point")}
    out["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    Path(RES).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("verify", "injection", "restore") if k in out},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
