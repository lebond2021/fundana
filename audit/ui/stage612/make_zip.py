# -*- coding: utf-8 -*-
import json, pathlib, zipfile
ROOT = pathlib.Path("C:/Users/nick/Documents/fund/fund/audit/ui/stage612")
out = ROOT / "ui_screenshots_stage612.zip"
keep_files = ["screenshot_index.json", "baseline_index.json", "after_index.json", "deployed_index.json", "README.md"]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for f in keep_files:
        p = ROOT / f
        if p.exists():
            z.write(p, "ui_screenshots_stage612/" + f)
    for grp in ("baseline", "after", "deployed"):
        for png in sorted((ROOT / grp).glob("*.png")):
            z.write(png, "ui_screenshots_stage612/" + grp + "/" + png.name)
idx = json.loads((ROOT / "screenshot_index.json").read_text(encoding="utf-8"))
with zipfile.ZipFile(out) as z:
    names = z.namelist()
print(json.dumps({"zip": str(out), "bytes": out.stat().st_size, "entries": len(names),
                  "index_total": idx["total"], "routes": idx["routes_covered"],
                  "has_readme": any(n.endswith("README.md") for n in names)}, ensure_ascii=False))
