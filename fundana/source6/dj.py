"""Stage 6.1 §六：蛋卷 DJ-03 分页与合并（只读，影子层）。

生产 dj_nav 只取第一页，默认 size=20 → 213907 需 26 页、213007 需 226 页，
不传 size 时只拿 20 行（3.9%）。本模块给出可复现的分页抓取与合并规则：

停止条件（任一命中即停，且都要留证）：
  1. 返回空 items；
  2. 本页与上一页"首日期+长度"完全相同（重复页，服务端忽略 page 参数时会出现）；
  3. 已取行数 >= total_items（total_items 只在 page 合法时可信，越界会返回 0）；
  4. 达到 max_pages 预算。

合并规则：同一日期多次出现时**后出现者覆盖前者**（修订），最后按日期升序；
输出带 revisions 计数，便于识别数据修订而不是静默去重。
"""
from __future__ import annotations

from dataclasses import dataclass, field

DEFAULT_PAGE_SIZE = 1000
DEFAULT_MAX_PAGES = 40


@dataclass
class PageMeta:
    pages: int = 0
    rows: int = 0
    stop_reason: str = "unknown"
    repeated_pages: int = 0
    total_items: int | None = None
    revisions: int = 0
    errors: list = field(default_factory=list)

    def as_dict(self):
        return {"pages": self.pages, "rows": self.rows, "stop_reason": self.stop_reason,
                "repeated_pages": self.repeated_pages, "total_items": self.total_items,
                "revisions": self.revisions, "errors": list(self.errors)}


def merge_dj_items(pages) -> tuple[list[dict], int]:
    """把多页 items 合并成按日期升序的唯一序列；返回 (items, revisions)。"""
    by_date: dict[str, dict] = {}
    revisions = 0
    for items in pages:
        for it in items or ():
            d = str(it.get("date") or "").strip()
            if not d:
                continue
            if d in by_date and _same_value(by_date[d], it):
                continue
            if d in by_date:
                revisions += 1
            by_date[d] = dict(it)
    return [by_date[d] for d in sorted(by_date)], revisions


def _same_value(a: dict, b: dict) -> bool:
    keys = ("nav", "value", "percentage")
    return all(str(a.get(k)) == str(b.get(k)) for k in keys)


def fetch_paged(fetch_page, code: str, *, page_size: int = DEFAULT_PAGE_SIZE,
                max_pages: int = DEFAULT_MAX_PAGES, start_page: int = 1) -> tuple[list[dict], PageMeta]:
    """fetch_page(code, page, size) -> dict(items=[...], total_items=int|None, raw=bytes|str)。

    任何一页失败都记录在 meta.errors 并停止，不把"部分成功"当完整历史。
    """
    meta = PageMeta()
    pages: list[list[dict]] = []
    prev_key = None
    total = None
    for i in range(max_pages):
        page = start_page + i
        try:
            got = fetch_page(code, page, page_size)
        except Exception as exc:                      # noqa: BLE001 - 分页失败要留证不中断
            meta.errors.append({"page": page, "error": "%s: %s" % (type(exc).__name__, exc)})
            meta.stop_reason = "error"
            break
        items = list((got or {}).get("items") or ())
        total = (got or {}).get("total_items", total)
        meta.pages += 1
        if not items:
            meta.stop_reason = "empty_page"
            break
        key = (str(items[0].get("date")), len(items))
        if prev_key == key:
            meta.repeated_pages += 1
            meta.stop_reason = "repeated_page"
            break
        prev_key = key
        pages.append(items)
        meta.rows += len(items)
        if total and meta.rows >= int(total):
            meta.stop_reason = "reached_total"
            break
    else:
        meta.stop_reason = "max_pages"
    merged, revisions = merge_dj_items(pages)
    meta.revisions = revisions
    meta.total_items = int(total) if total else None
    if meta.stop_reason == "unknown":
        meta.stop_reason = "no_pages"
    return merged, meta
