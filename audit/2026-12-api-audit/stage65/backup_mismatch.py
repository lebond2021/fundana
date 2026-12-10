#!/usr/bin/env python
"""Stage 6.5 §12.2：备份错配检测的确定性注入验证（不复制 8GB）。

做法：取一次真实备份目录，只改 manifest 里的 reports.generation（模拟"库快照旧、产物新"），
再调 backup.verify() / backup.latest() / backup.restore() 看是否被拒；随后还原 manifest。
这是**合成注入**，用于证明检测层有效；自然交叠的实测见 backup_conc_result.json。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, "/app")
from fundana import backup  # noqa: E402

OUT = Path("/out/bk_conc")
RES = "/out/backup_mismatch_result.json"


def main() -> int:
    dirs = sorted([p for p in OUT.iterdir() if p.is_dir()])
    if not dirs:
        print("no backup dir yet")
        return 2
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else dirs[-1]
    man_path = target / "manifest.json"
    orig = man_path.read_text(encoding="utf-8")
    man = json.loads(orig)
    out = {"dir": target.name, "db_generation": (man.get("db") or {}).get("generation"),
           "reports_generation_before": (man.get("reports") or {}).get("generation")}

    # 1) 干净状态
    clean = backup.verify(str(target))
    out["clean"] = {"ok": clean.get("ok"), "problems": clean.get("problems")}

    # 2) 注入：产物代次比库快照新 1（真实交叠的典型形态）
    man.setdefault("reports", {})["generation"] = int((man.get("db") or {}).get("generation") or 0) + 1
    man["reports"]["consistent_with_db"] = False
    man_path.write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    dirty = backup.verify(str(target))
    out["injected"] = {"ok": dirty.get("ok"), "problems": dirty.get("problems")}

    # 3) latest() 是否把它排除
    latest = backup.latest(str(OUT))
    out["latest_after_injection"] = Path(latest).name if latest else None

    # 4) restore 是否拒绝
    rdir = "/out/restore_from_dirty"
    if Path(rdir).exists():
        import shutil
        shutil.rmtree(rdir)
    try:
        r = backup.restore(str(target), rdir, overwrite=True)
        out["restore"] = {"ok": r.get("ok"), "problems": r.get("problems"), "stage": r.get("stage")}
    except Exception as exc:  # noqa: BLE001
        out["restore"] = {"error": "%s: %s" % (type(exc).__name__, exc)}

    man_path.write_text(orig, encoding="utf-8")
    out["restored_manifest"] = True
    Path(RES).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
