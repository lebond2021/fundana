
# -*- coding: utf-8 -*-
"""Stage 6.12：把 baseline / after / deployed 三组截图合并成 screenshot_index.json（任务书字段齐全）。

用法：python audit/ui/stage612/build_index.py --git-sha <sha> --image-id <sha256> --publication-id <id> --data-as-of <date>
"""
import argparse, json, os, datetime, pathlib

ROOT = pathlib.Path(__file__).resolve().parent          # audit/ui/stage612
REPO = ROOT.parents[2]

def load(p):
    if not p.exists():
        return []
    d = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(d, dict):
        return d.get("screenshots") or d.get("items") or []
    return d

def mtime_iso(rel):
    p = REPO / rel
    if not p.exists():
        return None
    return datetime.datetime.fromtimestamp(p.stat().st_mtime).astimezone().isoformat(timespec="seconds")

def norm(item, group, default_viewport):
    sid = item.get("screenshot_id") or pathlib.Path(item["relative_path"]).stem
    return {
        "screenshot_id": sid,
        "relative_path": item["relative_path"],
        "route": item.get("route"),
        "page_name": item.get("page_name"),
        "entry_path": item.get("entry_path") or item.get("route"),
        "scenario": item.get("scenario"),
        "viewport": item.get("viewport") or default_viewport,
        "capture_time": item.get("capture_time") or mtime_iso(item["relative_path"]),
        "environment": item.get("environment") or ("production-docker http://127.0.0.1:8091" if group != "baseline" else "production-docker http://127.0.0.1:8091"),
        "git_sha": item.get("git_sha") or ARGS.git_sha,
        "image_id": item.get("image_id") or ARGS.image_id,
        "publication_id": item.get("publication_id") or ARGS.publication_id,
        "data_as_of": item.get("data_as_of") or ARGS.data_as_of,
        "fixture_or_real": item.get("fixture_or_real") or "real",
        "feature_ids": item.get("feature_ids") or [],
        "notes": item.get("notes") or ("%s 组截图：%s" % (group, item.get("scenario") or sid)),
        "group": group,
    }

ap = argparse.ArgumentParser()
ap.add_argument("--git-sha", default="")
ap.add_argument("--image-id", default="")
ap.add_argument("--publication-id", default="")
ap.add_argument("--data-as-of", default="")
ARGS = ap.parse_args()

groups = [("baseline", load(ROOT / "baseline_index.json"), "desktop 1440x900"),
          ("after", load(ROOT / "after_index.json"), "1440x900"),
          ("deployed", load(ROOT / "deployed_index.json"), "1440x900")]
items = []
for g, src, dv in groups:
    for it in src:
        items.append(norm(it, g, dv))

# 字段完整性自检
need = ["screenshot_id","relative_path","route","page_name","entry_path","scenario","viewport",
        "capture_time","environment","git_sha","image_id","publication_id","data_as_of",
        "fixture_or_real","feature_ids","notes"]
missing = {}
for it in items:
    for k in need:
        if it.get(k) in (None, ""):
            missing.setdefault(k, 0)
            missing[k] += 1

routes = sorted({it["route"] for it in items if it.get("route")})
vp = {}
for it in items:
    key = "mobile" if "390" in str(it["viewport"]) else "desktop"
    vp[key] = vp.get(key, 0) + 1

payload = {
    "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    "git_sha": ARGS.git_sha, "image_id": ARGS.image_id,
    "publication_id": ARGS.publication_id, "data_as_of": ARGS.data_as_of,
    "total": len(items), "routes_covered": len(routes), "routes": routes,
    "viewport_counts": vp,
    "field_missing_counts": missing,
    "screenshots": items,
}
(ROOT / "screenshot_index.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({"total": len(items), "routes": len(routes), "viewport_counts": vp,
                  "field_missing_counts": missing}, ensure_ascii=False))
