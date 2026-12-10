import json, sqlite3, sys
c = sqlite3.connect("file:%s?mode=ro" % sys.argv[1], uri=True)
c.row_factory = sqlite3.Row
rows = [dict(r) for r in c.execute("SELECT lock_name, run_id, owner, acquired_at,"
                                   " heartbeat_at, released_at, fence FROM daily_lock")]
print(json.dumps(rows, ensure_ascii=False, indent=1))
