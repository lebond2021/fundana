"""G6 前置：从 G1 一致性状态包恢复到独立卷（只读挂载备份目录）。

用法（容器内）：
  python -c "import runpy,sys; sys.argv=['x','/backup/<dir>','/restore']; runpy.run_path('/s/restore_g6.py', run_name='__main__')"
"""
import json
import sys

from fundana import backup as B

src = sys.argv[1]
dst = sys.argv[2]
out = B.restore(src, dst)
print("RESTORE_JSON " + json.dumps(out, ensure_ascii=False))
