import hashlib, os
for root, dirs, fs in os.walk("fundana"):
    dirs.sort()
    for f in sorted(fs):
        if f.endswith(".py"):
            p = os.path.join(root, f)
            h = hashlib.sha256(open(p, "rb").read()).hexdigest()
            print(h + "  " + p.replace(os.sep, "/"))
