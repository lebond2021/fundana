import sys, re, json
sys.path.insert(0, r"C:\Users\nick\Documents\fund\fund\audit\2026-12-api-audit\stage613\_libs")
from pypdf import PdfReader
p = r"C:\Users\nick\Documents\fund\fund\audit\2026-12-api-audit\stage613\pdf_cache\AN202611111831605911.pdf"
r = PdfReader(p)
t = "\n".join((pg.extract_text() or "") for pg in r.pages)
t1 = re.sub(r"\s+", " ", t)
for kw in ("本次分红方案", "每10份", "权益登记日", "除息日", "现金红利"):
    for m in re.finditer(kw, t1):
        print(kw, "->", t1[max(0,m.start()-120):m.start()+160])
        break
print("---head---")
print(t1[:700])