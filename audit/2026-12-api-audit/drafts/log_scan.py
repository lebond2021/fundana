import os, io
p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sched.log")
lines = open(p, encoding="utf-8", errors="replace").read().splitlines()
keys = ["\u6709\u6548\u51c0\u503c\u65e5", "\u5feb\u7167", "as_of", "nav_date"]
for i, l in enumerate(lines):
    if any(k in l for k in keys):
        print(i, l[:200])
