import os, sys
p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sched.log")
lines = open(p, encoding="utf-8", errors="replace").read().splitlines()
a, b = int(sys.argv[1]), int(sys.argv[2])
for i in range(a, min(b, len(lines))):
    print(i, lines[i][:220])
