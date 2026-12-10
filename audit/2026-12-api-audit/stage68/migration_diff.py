import json, sqlite3, sys

OLD = sys.argv[1]
NEW = sys.argv[2]


def tables(path):
    c = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
    names = [r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    out = {}
    for n in names:
        if n.startswith("sqlite_"):
            continue
        try:
            out[n] = c.execute('SELECT COUNT(*) FROM "%s"' % n).fetchone()[0]
        except sqlite3.Error as exc:
            out[n] = "ERR:%s" % exc
    c.close()
    return out


old = tables(OLD)
new = tables(NEW)
common = sorted(set(old) & set(new))
added = sorted(set(new) - set(old))
removed = sorted(set(old) - set(new))
diffs = {t: {"old": old[t], "new": new[t]} for t in common if old[t] != new[t]}
out = {"old_db": OLD, "new_db": NEW,
       "old_tables": len(old), "new_tables": len(new),
       "added_tables": added, "removed_tables": removed,
       "row_count_diffs": diffs,
       "checked_common": len(common)}
print(json.dumps(out, ensure_ascii=False, indent=2))
