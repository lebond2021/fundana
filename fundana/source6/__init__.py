"""Stage 6 多数据源隔离层（不进入生产调用链）。

生产代码不得 import 本包；影子运行脚本在 audit/ 下显式引用。
"""
from .contracts import NavObservation, ContractError, PARSER_VERSION  # noqa: F401
