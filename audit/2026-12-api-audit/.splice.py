
import io, sys
p = "fundana/publish/gate.py"
lines = io.open(p, encoding="utf-8").read().split("\n")
start = next(i for i, l in enumerate(lines) if l.startswith("    # 5 校验（P0-03）"))
end = next(i for i, l in enumerate(lines) if l.startswith("    # 6 产物与 manifest 不一致"))
new = io.open("audit/2026-12-api-audit/.gate_block5.txt", encoding="utf-8").read().rstrip("\n").split("\n")
out = lines[:start] + new + [""] + lines[end:]
io.open(p, "w", encoding="utf-8", newline="\n").write("\n".join(out))
print("replaced lines", start + 1, "..", end, "->", len(new))
