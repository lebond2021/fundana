
import sqlite3, datetime
c = sqlite3.connect('file:/app/var/db/fundana.db', uri=False)
now = datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S+08:00')
cur = c.execute("UPDATE run SET status='abandoned', finished_at=?, abandon_reason='stage611 lifecycle-sync 两次启动失败：列名不符 / 输出路径权限，进程退出前未提交，无数据写入' WHERE run_id IN ('20261211T102737-lifecycle-sync-fa47cb','20261211T102818-lifecycle-sync-87be37') AND status='running'", (now,))
print('marked', cur.rowcount)
c.commit()
print(list(c.execute("SELECT run_id,status,abandon_reason FROM run WHERE mode='lifecycle-sync' ORDER BY started_at")))
