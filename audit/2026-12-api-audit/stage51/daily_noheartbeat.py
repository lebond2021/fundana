import sys, time
sys.path.insert(0, '/app')
from fundana import lock
lock.DEFAULT_HEARTBEAT = 3600.0     # 本次隔离演练：关掉心跳线程，验证是否它造成写锁竞争
from fundana import cli
sys.argv = ['fundana', 'daily']
raise SystemExit(cli.main())
