import json
from pathlib import Path
d = json.loads(Path("C:/Users/nick/Documents/fund/fund/audit/ui/stage614/rank_dom_check.json").read_text(encoding="utf-8"))
m = d["modes"]["mobile_core"]
print({k: v for k, v in m.items() if k != "diffs"})
for x in (m.get("diffs") or [])[:6]:
    print(x)
