"""发布指针：优先目录符号链接，无权限时退化为同名文本指针。

为什么需要这一层
----------------
POSIX（Linux / WSL / macOS）历来用 `reports/.publication_current` 这个**目录符号链接**
指向当前 revision，靠 `os.replace` 完成原子提交。原生 Windows 有两个硬约束：

1. 未开启「开发者模式」时 `os.symlink(..., target_is_directory=True)` 抛
   `WinError 1314 客户端没有所需的特权`（见 docs/windows.md §0）；
2. 即便开了开发者模式，`os.replace` 覆盖**目录符号链接**在 `MoveFileExW` 上不可靠，
   第二次 publish 起就会失败。

所以这里把「当前发布指向哪个 revision」抽象成可替换指针：

* 先按历史行为建符号链接（tmp + `os.replace`，原子）；
* 建不出来就退化为同名**文本指针**：文件内容是一行相对 `report_root` 的目标路径，
  写入同样是「tmp + `os.replace`」，读端两种形态都接受。

对外语义完全一致：`read()` 返回解析后的 revision 目录，并做逃逸校验。
指针形态记录在 `publication_state.json` 之外的返回值里（`commit()` 的 `pointer_kind`），
便于 `fundana verify` 与运行手册区分平台差异。
"""
from __future__ import annotations

import os
from pathlib import Path

from . import fsio


class PointerError(RuntimeError):
    """指针缺失、非法或指向越界。"""


def kind(root: Path, name: str) -> str:
    """返回 `symlink` / `file` / `none`，只用于诊断，不做校验。"""
    pointer = Path(root) / name
    if pointer.is_symlink():
        return "symlink"
    if pointer.is_file():
        return "file"
    return "none"


def _unlink_any(path: Path) -> None:
    """删文件或符号链接；目录链接在 Windows 上是链接而不是目录，单独处理。"""
    try:
        if path.is_symlink() or path.is_file():
            path.unlink()
        elif path.is_dir():
            raise PointerError("指针位置是真实目录，拒绝覆盖: %s" % path)
    except FileNotFoundError:
        pass


def write(root: Path, name: str, rel: str) -> str:
    """把当前发布切到 `rel`（相对 report_root 的路径），返回实际使用的形态。"""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    pointer = root / name
    rel_posix = str(rel).replace(os.sep, "/")
    tmp = root / (name + ".tmp")
    if pointer.is_dir() and not pointer.is_symlink():
        raise PointerError("指针位置是真实目录，拒绝覆盖: %s" % pointer)
    _unlink_any(tmp)

    try:
        os.symlink(rel_posix, tmp, target_is_directory=True)
        try:
            os.replace(tmp, pointer)
            return "symlink"
        except OSError:
            _unlink_any(tmp)
            raise
    except OSError:
        # 没有符号链接权限（WinError 1314），或无法用 os.replace 覆盖目录链接：
        # 退化为文本指针。先把旧链接挪开（rename 是原子的），再 replace 文本。
        previous = root / (name + ".prev")
        _unlink_any(previous)
        if pointer.is_symlink():
            os.replace(pointer, previous)
        _unlink_any(tmp)
        fsio.durable_write_text(tmp, rel_posix + "\n")
        os.replace(tmp, pointer)
        _unlink_any(previous)
        return "file"


def read(root: Path, name: str) -> Path:
    """解析指针并校验：必须在 report_root 内、目标目录存在。"""
    root = Path(root).resolve()
    pointer = root / name
    if pointer.is_symlink():
        target = pointer.resolve()
    elif pointer.is_file():
        raw = pointer.read_text(encoding="utf-8").strip()
        if not raw:
            raise PointerError("publication_unavailable: 文本指针为空: %s" % pointer)
        candidate = Path(raw)
        if candidate.is_absolute():
            raise PointerError("revision 逃逸 report_root: %s" % candidate)
        target = (root / candidate).resolve()
    else:
        raise PointerError("publication_unavailable: %s 不存在（既非符号链接也非文本指针）" % pointer)

    if root not in target.parents and target != root:
        raise PointerError("revision 逃逸 report_root: %s" % target)
    if not target.is_dir():
        raise PointerError("revision 目录不存在: %s" % target)
    return target
