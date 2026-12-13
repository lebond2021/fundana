
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
CTX='0b52fa3767a4f30ace88b1caea24aaae'
print('== universe_scope_v2 contexts (latest 6) ==')
for r in c.execute("select context_id, count(*) n, min(created_at), max(created_at) from universe_scope_v2 group by context_id order by max(created_at) desc limit 6"):
    print(dict(r))
print()
print('== gen102 ctx pool x included ==')
for r in c.execute("select pool, included, count(*) n from universe_scope_v2 where context_id=? group by pool, included", (CTX,)):
    print(dict(r))
print()
print('== gen102 ctx lifecycle_state x disclosure_expected ==')
for r in c.execute("select lifecycle_state, disclosure_expected, count(*) n from universe_scope_v2 where context_id=? group by lifecycle_state, disclosure_expected order by n desc", (CTX,)):
    print(dict(r))
print()
print('== gen102 ctx reason top 40 ==')
for r in c.execute("select reason, count(*) n from universe_scope_v2 where context_id=? group by reason order by n desc limit 40", (CTX,)):
    print(dict(r))
