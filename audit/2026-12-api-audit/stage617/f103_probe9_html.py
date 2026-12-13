import gzip, re
p = "/app/var/raw/sha256/f3/f3306e18e857ba3d2023a9be5f509f1035e4d5bc56b7a18d7e6948d85ae3d5d8.gz"
raw = gzip.open(p, "rb").read().decode("utf-8", "ignore")
i = raw.find("成立日期")
print("idx", i, "len", len(raw))
print(repr(raw[max(0,i-200):i+300]))
for kw in ("基金经理","资产规模","管理费率"):
    j = raw.find(kw)
    print("\n==", kw, j)
    print(repr(raw[max(0,j-120):j+200]))
