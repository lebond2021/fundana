"""小工具：可移植的「写文件 + 刷盘」。

POSIX 上 `os.fsync` 接受只读句柄，Windows 上只读句柄调 `_commit()` 直接
`OSError: [Errno 9] Bad file descriptor`。项目原先用 `open("rb") + fsync` 做落盘确认，
在原生 Windows 上必崩，所以统一走这里：

* 用 `os.open(path, O_WRONLY | O_CREAT | O_TRUNC)` 拿写句柄，写完 `fsync` 再关闭；
* 刷盘失败只影响持久性、不影响正确性（数据已经写进页缓存），因此不抛错。
"""
from __future__ import annotations

import os
from pathlib import Path


def durable_write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    """整体覆盖写入并尽力刷盘。调用方负责临时文件 + `os.replace` 的原子性。"""
    data = text.encode(encoding)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0))
    try:
        os.write(fd, data)
        try:
            os.fsync(fd)
        except OSError:
            pass
    finally:
        os.close(fd)
