# -*- coding: utf-8 -*-
import json, pathlib, subprocess
root = pathlib.Path("C:/Users/nick/Documents/fund/fund/backups")
for name in ["prod-pre102","prod-pre103","prod-pre104","pre1016-holdings","raw63","s66-verify","drill",
             "20261208T165237-drill-consistent2","20261209T140043-rc19-rehearsal","20261209T073914-daily",
             "20261208T230705-daily","20261210T213359-daily",
             "20261211T134800-pre-1.0.19","20261210T220640-pre-1.0.11","20261210T182952-pre-1.0.8",
             "prod-pre106","20261211T074346-daily","20261210T080503-daily"]:
    p = root / name
    if not p.exists():
        print("MISSING", name); continue
    mans = list(p.glob("manifest.json")) + list(p.glob("*/manifest.json"))
    info = {}
    if mans:
        m = json.loads(mans[0].read_text(encoding="utf-8"))
        db = m.get("db") or {}
        info = {"schema": db.get("schema_version"), "gen": db.get("generation"),
                "valid": m.get("valid"), "created": m.get("created_at"),
                "raw": bool(m.get("includes_raw") or (m.get("paths") or {}).get("raw")),
                "marker": (mans[0].parent / "PROTECTED").exists()}
    size = 0
    for f in p.rglob("*"):
        if f.is_file():
            size += f.stat().st_size
    print("%-40s %10.2fGB %s" % (name, size/1e9, json.dumps(info, ensure_ascii=False)))
