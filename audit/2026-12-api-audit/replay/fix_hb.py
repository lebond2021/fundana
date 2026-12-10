import json, os, time
p = '/app/var/state/scheduler-heartbeat.json'
d = json.load(open(p, encoding='utf-8'))
d['last_exit'] = 0
d['note'] = '2026-12-08 13:27 手工 daily --force 成功（gen 94），07:30 那次失败已被覆盖'
d['updated_at'] = time.time()
d['updated_at_local'] = time.strftime('%Y-%m-%dT%H:%M:%S')
tmp = p + '.tmp'
open(tmp, 'w', encoding='utf-8').write(json.dumps(d, ensure_ascii=False, indent=2))
os.replace(tmp, p)
print(open(p, encoding='utf-8').read())
