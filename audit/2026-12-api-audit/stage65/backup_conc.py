#!/usr/bin/env python
"""Stage 6.5 §12：备份并发一致性实测（最终候选 rc31，隔离卷）。

流程：
  1. 子进程启动一次真实完整备份（7.7GB DB + reports tar）
  2. 备份进行中，主进程真实发布一次（新 generation 写 reports + DB）
  3. 收子进程：应判定不一致并拒绝（exit 1 + FAILED_MARKER + manifest.valid=false）
  4. 自带的自动重试同样会失败（发布在第一次备份期间完成）→ 保留失败现场
  5. 再跑一次干净备份：应 valid=true、verify ok、reports 与 DB 同代
输出 /out/backup_conc_result.json
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, "/app")
from fundana import config as config_mod, db, backup, publish  # noqa: E402

ROOT = Path("/work/root")
OUT = Path("/out/bk_conc")
RES = "/out/backup_conc_result.json"


def mkroot():
    if ROOT.exists():
        shutil.rmtree(ROOT)
    ROOT.mkdir(parents=True)
    shutil.copytree("/app/config", ROOT / "config")
    (ROOT / "var" / "db").mkdir(parents=True)
    os.symlink("/work/var/db/fundana.db", ROOT / "var" / "db" / "fundana.db")
    os.symlink("/work/reports", ROOT / "reports")
    return ROOT


def worker(out, label):
    cfg = config_mod.load_config(str(mkroot()))
    res = backup.create(cfg, out, label=label, include_reports=True, prune=False)
    print(json.dumps({"worker": label, "valid": res.get("valid"),
                      "manifest": res.get("manifest_path"),
                      "elapsed": res.get("elapsed_s")}, ensure_ascii=False))
    return 0 if res.get("valid") else 1


def latest_dir(out):
    ds = sorted([p for p in Path(out).iterdir() if p.is_dir()])
    return ds[-1] if ds else None


def main():
    out = {"started": db.now_iso(), "steps": []}
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    cfg = config_mod.load_config(str(mkroot()))
    conn = db.connect(cfg)
    before = conn.execute("SELECT MAX(generation) FROM publication").fetchone()[0]
    out["generation_before"] = before

    env = dict(os.environ, PYTHONPATH="/app")
    t0 = time.time()
    proc = subprocess.Popen([sys.executable, __file__, "--worker", str(OUT),
                             "conc-first"], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    out["steps"].append({"step": "worker_started", "at": db.now_iso()})
    time.sleep(70)          # 让备份真正进入 DB 复制/打包阶段
    # 真实发布：写 reports + DB（备份期间）
    run_row = conn.execute("SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()
    pub = {"error": None}
    try:
        built = publish.build(conn, cfg, run_row["run_id"])
        res = publish.commit(cfg, built, run_row["run_id"], conn, allow_older=True,
                             allow_republish=True)
        pub = {"run_id": run_row["run_id"], "generation": res["generation"],
               "revision": built["revision_path"]}
    except Exception as exc:                 # noqa: BLE001
        pub = {"error": "%s: %s" % (type(exc).__name__, exc)}
    out["publish_during_backup"] = pub
    out["steps"].append({"step": "publish_done", "at": db.now_iso(),
                         "elapsed_s": round(time.time() - t0, 1)})

    worker_out, _ = proc.communicate(timeout=3600)
    out["worker_first"] = {"exit": proc.returncode, "tail": worker_out[-1500:]}
    d1 = latest_dir(OUT)
    if d1:
        man = json.loads((d1 / "manifest.json").read_text(encoding="utf-8"))
        out["first_backup"] = {
            "dir": d1.name, "valid": man.get("valid"),
            "failure": (man.get("failure") or {}),
            "reports": {k: (man.get("reports") or {}).get(k)
                        for k in ("generation", "consistent_with_db", "pointer")},
            "db_generation": (man.get("db") or {}).get("generation"),
            "marker_exists": (d1 / "FAILED_MARKER").exists() or
                             (d1 / "failure.json").exists(),
        }
        out["first_verify"] = backup.verify(str(d1))
        out["first_latest"] = str(backup.latest(str(OUT)))

    # 再次备份（此时发布已结束，应当一致）
    t1 = time.time()
    res2 = backup.create(cfg, str(OUT), label="conc-retry", include_reports=True, prune=False)
    d2 = latest_dir(OUT)
    man2 = json.loads((d2 / "manifest.json").read_text(encoding="utf-8"))
    out["retry_backup"] = {"dir": d2.name, "valid": man2.get("valid"),
                           "elapsed_s": round(time.time() - t1, 1),
                           "generation": (man2.get("db") or {}).get("generation"),
                           "reports_consistent": (man2.get("reports") or {}).get("consistent_with_db")}
    out["retry_verify"] = backup.verify(str(d2))
    out["dirs"] = sorted(p.name for p in OUT.iterdir() if p.is_dir())
    out["finished"] = db.now_iso()
    Path(RES).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: out.get(k) for k in ("first_backup", "retry_backup", "publish_during_backup")},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--worker":
        raise SystemExit(worker(sys.argv[2], sys.argv[3]))
    raise SystemExit(main())
