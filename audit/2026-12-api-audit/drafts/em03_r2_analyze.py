
import json, pathlib
p = pathlib.Path("audit/2026-12-api-audit/samples_em03.jsonl")
rows = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
g = [r for r in rows if r["gsz"] is not None]
print("gsz_samples", len(g))
print("nonzero_gszzl", sum(1 for r in g if r["gszzl"] not in (None,0,0.0)))
print("distinct_gszzl", sorted({r["gszzl"] for r in g if r["gszzl"]}))
print("distinct_gztime", len({r["gztime"] for r in g}), min(r["gztime"] for r in g), max(r["gztime"] for r in g))
print("funds", len({r["fcode"] for r in rows}), "funds_gsz", len({r["fcode"] for r in g}))
print("rows", len(rows))
