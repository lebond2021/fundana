import sqlite3, json, os
from collections import Counter
p = '/data/db/fundana-backup-20261208T1320.db'
c = sqlite3.connect('file:%s?immutable=1' % p, uri=True); c.row_factory = sqlite3.Row
raw_root = '/data/raw/sha256'
print('raw_root_exists=', os.path.isdir(raw_root), 'files=', sum(len(f) for _,_,f in os.walk(raw_root)))
rows = c.execute("SELECT source_id, key, last_raw_sha256, last_status FROM source_state WHERE last_raw_sha256 IS NOT NULL AND last_raw_sha256<>''").fetchall()
db_shas = {r[0] for r in c.execute("SELECT sha256 FROM raw_object")}
stat = {'db_yes_file_yes':0,'db_yes_file_no':0,'db_no_file_yes':0,'db_no_file_no':0}
miss = []
for r in rows:
    sha = r['last_raw_sha256']
    ind = sha in db_shas
    inf = os.path.exists(os.path.join(raw_root, sha[:2], sha + '.gz'))
    stat[('db_yes' if ind else 'db_no') + '_' + ('file_yes' if inf else 'file_no')] += 1
    if not ind:
        miss.append((r['source_id'], r['last_status']))
print(json.dumps({'stat':stat,'total':len(rows),'missing_in_db':len(miss),
                  'missing_by_source':Counter(s for s,_ in miss).most_common(8),
                  'missing_by_status':Counter(s for _,s in miss).most_common(),
                  'raw_object_rows':len(db_shas)}, ensure_ascii=False))
