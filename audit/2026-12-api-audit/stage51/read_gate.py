
import json, sys, pathlib
p = pathlib.Path(sys.argv[1])
m = json.loads(p.read_text(encoding="utf-8"))
g = m.get("gate") or {}
print("GATE_JSON " + json.dumps({"status": g.get("status"), "blocks": g.get("blocks"),
      "warnings": g.get("warnings"),
      "checks": [{k: c.get(k) for k in ("name","status","detail")} for c in (g.get("checks") or [])]},
      ensure_ascii=False, default=str))
print("COUNTS " + json.dumps(m.get("counts"), ensure_ascii=False))
