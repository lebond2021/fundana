import hashlib, os
roots = ["fundana", "deploy/docker"]
for root in roots:
    for dirpath, dirs, fs in os.walk(root):
        dirs.sort()
        for f in sorted(fs):
            if f.endswith(".py") or f.endswith(".sh"):
                p = os.path.join(dirpath, f)
                h = hashlib.sha256(open(p, "rb").read()).hexdigest()
                print(h + "  " + p.replace(os.sep, "/"))
