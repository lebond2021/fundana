"""B1 快照 showday 标签安全性（F-39）——按 Stage 6.4 §5.4 的 16 个场景验收。

判定用 cur/prev 交叉命中：标签正确时 prev 命中 showday[1]≈1，标签超前时 cur 命中≈1。
只有 normal 才写 canonical；suspect/unknown 一律不写，延后到下一轮。
"""
import sqlite3
import unittest
from unittest import mock

from fundana import collect
from fundana.fetch.http import FetchResult

D, P, P2 = "2026-12-09", "2026-12-08", "2026-12-05"

DDL = """
CREATE TABLE fund_nav_daily(fcode TEXT, nav_date TEXT, unit_nav REAL, acc_nav REAL,
  growth_pct REAL, nav_source TEXT, raw_sha256 TEXT, revision_no INTEGER,
  PRIMARY KEY(fcode, nav_date));
CREATE TABLE fund_nav_revision(fcode TEXT, nav_date TEXT, detected_at TEXT, old_unit REAL,
  new_unit REAL, old_growth REAL, new_growth REAL, source TEXT,
  PRIMARY KEY(fcode, nav_date, detected_at));
CREATE TABLE fund_buyable_daily(fcode TEXT, business_date TEXT, purchase_status TEXT,
  redemption_status TEXT, buyable_state TEXT, next_open_date TEXT, min_purchase REAL,
  fee_pct REAL, raw_sha256 TEXT, PRIMARY KEY(fcode, business_date));
CREATE TABLE src_directory(code TEXT, business_date TEXT, type_text TEXT);
"""


def codes(n=60):
    return ["%06d" % (i + 1) for i in range(n)]


class Batch:
    """构造一批 B1 行：k 只已披露当日，其余仍是上一交易日的值。"""

    def __init__(self, n=60, disclosed=0, flat=0, d2_equals_d1=False):
        self.codes = codes(n)
        base = {c: round(1.0 + i * 0.001, 6) for i, c in enumerate(self.codes)}
        self.d2 = dict(base)
        self.d1 = {c: (base[c] if d2_equals_d1 else round(base[c] + 0.02, 6)) for c in self.codes}
        self.d0 = {c: round(self.d1[c] + 0.03, 6) for c in self.codes}
        self.rows = []
        for i, c in enumerate(self.codes):
            if i < disclosed:
                cur = self.d0[c]
                if i < flat:      # 已披露但当日净值与上一日相同
                    cur = self.d1[c]
                prev = self.d1[c]
            else:
                cur, prev = self.d1[c], self.d2[c]
            self.rows.append({"code": c, "unit_nav": cur, "acc_nav": cur, "growth_pct": 0.01,
                              "prev_unit_nav": prev, "prev_acc_nav": prev,
                              "purchase_status": "开放申购", "redemption_status": "开放赎回",
                              "next_open_date": None, "min_purchase": 10.0, "fee_now_pct": 0.08})


class FakeFetcher:
    def __init__(self, conn, text="BODY", sha="sha-1"):
        self.conn = conn
        self.text = text
        self.sha = sha
        self.failures = []

    def get(self, source_id, key=None, **kwargs):
        return FetchResult(source_id, key, "u", 200, self.text, self.sha, True, "ok")

    def mark_business_failure(self, result, status, message):
        self.failures.append((status, message))
        return result


class SnapshotSafetyTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(DDL)
        self.conn.executemany(
            "INSERT INTO src_directory(code, business_date, type_text) VALUES(?,?,?)",
            [(c, D, "债券型-长债") for c in codes()])
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def seed(self, nav_date, values, source="em_pzd"):
        self.conn.executemany(
            "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, nav_source, revision_no)"
            " VALUES(?,?,?,?,?,0)",
            [(c, nav_date, v, v, source) for c, v in values.items()])
        self.conn.commit()

    def run_snapshot(self, showday, rows, business_date=D, sha="sha-1"):
        parsed = {"showday": showday, "rows": rows, "declared_total": len(rows)}
        fetcher = FakeFetcher(self.conn, sha=sha)
        with mock.patch.object(collect.parsers, "parse_nav_snapshot", return_value=parsed):
            return collect.collect_nav_snapshot(fetcher, business_date)

    def count_on(self, nav_date):
        return self.conn.execute(
            "SELECT COUNT(*) FROM fund_nav_daily WHERE nav_date=?", (nav_date,)).fetchone()[0]

    # ── 1. 全部未披露（真实 12-09 16:30 形态）────────────────
    def test_all_undisclosed_is_suspect_and_writes_nothing(self):
        b = Batch(disclosed=0)
        self.seed(P2, b.d2)
        self.seed(P, b.d1)
        res = self.run_snapshot([D, P], b.rows)
        self.assertEqual(res["verdict"], "suspect")
        self.assertEqual(res["verdict_cur_ratio"], 1.0)
        self.assertEqual(res["verdict_prev_ratio"], 0.0)
        self.assertEqual(res["write_policy"], "deferred_unverified_label")
        self.assertEqual(res["written"], 0)
        self.assertEqual(res["deferred_rows"], 60)
        self.assertEqual(res["nav_date"], P)
        self.assertEqual(res["previous_written"], 0)
        self.assertEqual(self.count_on(D), 0)

    # ── 2. 全部正常披露 ─────────────────────────────────────
    def test_all_disclosed_writes_today(self):
        b = Batch(disclosed=60)
        self.seed(P, b.d1)
        res = self.run_snapshot([D, P], b.rows)
        self.assertEqual(res["verdict"], "normal")
        self.assertEqual(res["verdict_prev_ratio"], 1.0)
        self.assertEqual(res["written"], 60)
        self.assertEqual(self.count_on(D), 60)
        self.assertEqual(res["deferred_rows"], 0)

    # ── 3. 混合披露 10/30/50/70/90 ──────────────────────────
    def test_mixed_disclosure_ratios(self):
        # 90% 已披露时批次判 normal，但 6 只未披露的逐只被 laggard 过滤掉
        for pct, verdict, written in ((10, "suspect", 0), (30, "unknown", 0),
                                      (50, "unknown", 0), (70, "unknown", 0),
                                      (90, "normal", 54)):
            with self.subTest(pct=pct):
                self.conn.execute("DELETE FROM fund_nav_daily")
                b = Batch(disclosed=int(60 * pct / 100))
                self.seed(P2, b.d2)
                self.seed(P, b.d1)
                res = self.run_snapshot([D, P], b.rows, sha="sha-%d" % pct)
                self.assertEqual(res["verdict"], verdict)
                self.assertEqual(res["written"], written)
                self.assertEqual(self.count_on(D), written)

    def test_laggard_rows_are_skipped_inside_normal_batch(self):
        b = Batch(disclosed=54)          # 54 只已披露，6 只还是昨日值
        self.seed(P, b.d1)
        res = self.run_snapshot([D, P], b.rows)
        self.assertEqual(res["verdict"], "normal")
        self.assertEqual(res["laggard_skipped"], 6)
        self.assertEqual(res["written"], 54)
        lag = b.codes[-1]                # 最后 6 只没披露
        self.assertNotIn(D, [r["nav_date"] for r in self.conn.execute(
            "SELECT nav_date FROM fund_nav_daily WHERE fcode=?", (lag,))])
        got = self.conn.execute(
            "SELECT unit_nav FROM fund_nav_daily WHERE fcode=? AND nav_date=?", (lag, P)).fetchone()[0]
        self.assertAlmostEqual(got, b.d1[lag], places=6)   # prev 字段没有把 d2 值写到 d1

    # ── 4. 已披露但当日值等于昨日（平盘）───────────────────
    def test_flat_disclosed_rows_still_written(self):
        b = Batch(disclosed=60, flat=18)     # 18 只平盘、42 只变动
        self.seed(P, b.d1)
        res = self.run_snapshot([D, P], b.rows)
        self.assertEqual(res["verdict"], "normal")
        self.assertAlmostEqual(res["verdict_cur_ratio"], 0.3, places=6)
        self.assertEqual(res["verdict_prev_ratio"], 1.0)
        self.assertEqual(self.count_on(D), 60)

    def test_flat_noise_does_not_break_normal_verdict(self):
        # 生产实测：连续两日完全同值的基金占 9.7%~47.1%，不能把平盘当"标签超前"
        b = Batch(disclosed=60, flat=28)
        self.seed(P, b.d1)
        res = self.run_snapshot([D, P], b.rows)
        self.assertEqual(res["verdict"], "normal")

    # ── 5. 连续多日同值 ─────────────────────────────────────
    def test_consecutive_identical_values_are_ambiguous(self):
        b = Batch(disclosed=0, d2_equals_d1=True)
        self.seed(P2, b.d2)
        self.seed(P, b.d1)
        res = self.run_snapshot([D, P], b.rows)
        self.assertEqual(res["verdict"], "unknown")
        self.assertEqual(res["verdict_cur_ratio"], 1.0)
        self.assertEqual(res["verdict_prev_ratio"], 1.0)
        self.assertEqual(self.count_on(D), 0)
        self.assertEqual(self.count_on(P), 60)

    # ── 6. 同日历史净值修订 ─────────────────────────────────
    def test_same_day_revision_is_recorded(self):
        b = Batch(disclosed=60)
        self.seed(P, b.d1)
        old = {c: round(v - 0.05, 6) for c, v in b.d0.items()}
        self.seed(D, old)
        res = self.run_snapshot([D, P], b.rows, sha="sha-rev")
        self.assertEqual(res["verdict"], "normal")
        self.assertGreaterEqual(res["revisions"], 1)
        got = self.conn.execute(
            "SELECT new_unit, old_unit FROM fund_nav_revision WHERE fcode=?", (b.codes[0],)
        ).fetchone()
        self.assertIsNotNone(got)
        self.assertAlmostEqual(got["new_unit"], b.d0[b.codes[0]], places=6)

    # ── 7. 样本不足 50 ──────────────────────────────────────
    def test_insufficient_sample_is_unknown_and_never_writes(self):
        self.conn.execute("DELETE FROM src_directory")
        self.conn.executemany(
            "INSERT INTO src_directory(code, business_date, type_text) VALUES(?,?,?)",
            [(c, D, "债券型-长债") for c in codes(10)])
        self.conn.commit()
        b = Batch(n=10, disclosed=0)
        self.seed(P2, b.d2)
        self.seed(P, b.d1)
        res = self.run_snapshot([D, P], b.rows)
        self.assertEqual(res["verdict"], "unknown")
        self.assertEqual(res["verdict_reason"], "insufficient_sample")
        self.assertEqual(res["written"], 0)
        self.assertEqual(self.count_on(D), 0)

    # ── 8. 参照历史被污染 ───────────────────────────────────
    def test_polluted_reference_is_unknown_and_keeps_trusted_rows(self):
        b = Batch(disclosed=60)
        polluted = {c: round(v + 0.5, 6) for c, v in b.d1.items()}
        self.seed(P, polluted)            # 12-08 参照本身是脏的
        trusted = {c: round(v + 0.9, 6) for c, v in b.d1.items()}
        self.seed(D, trusted)             # D 已有可信行
        res = self.run_snapshot([D, P], b.rows, sha="sha-bad")
        self.assertEqual(res["verdict"], "unknown")
        self.assertEqual(res["written"], 0)
        got = self.conn.execute(
            "SELECT unit_nav FROM fund_nav_daily WHERE fcode=? AND nav_date=?",
            (b.codes[0], D)).fetchone()[0]
        self.assertAlmostEqual(got, trusted[b.codes[0]], places=6)

    # ── 9. 参照日期不存在 ───────────────────────────────────
    def test_missing_reference_rows_is_unknown(self):
        b = Batch(disclosed=60)
        res = self.run_snapshot([D, P], b.rows)   # 库里没有 12-08
        self.assertEqual(res["verdict"], "unknown")
        self.assertEqual(res["verdict_reason"], "no_reference_rows")
        self.assertEqual(res["written"], 0)
        self.assertEqual(res["nav_date"], P)

    # ── 10. 上游标签异常 ────────────────────────────────────
    def test_empty_label_is_provider_null(self):
        res = self.run_snapshot([], Batch().rows)
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "provider_null")

    def test_reversed_label_order_is_unknown(self):
        b = Batch(disclosed=60)
        self.seed(P, b.d1)
        res = self.run_snapshot([D, "2026-12-10"], b.rows)
        self.assertEqual(res["verdict"], "unknown")
        self.assertEqual(res["verdict_reason"], "no_reference_date")
        self.assertEqual(res["written"], 0)
        self.assertEqual(self.count_on(D), 0)

    # ── 11. 周末/节后首个交易日 ─────────────────────────────
    def test_first_trading_day_after_weekend_uses_label_date(self):
        b = Batch(disclosed=60)
        res = self.run_snapshot(["2026-12-04", "2026-12-03"], b.rows,
                                business_date="2026-12-07")
        # §5.3：不等于业务日不等于"合法上一交易日"——库里没有 12-03 的正式净值做对照，
        # 只能写（写过去日期不可能伪造未来）但结论降为 unverified，逐行标未证实。
        self.assertEqual(res["verdict"], "normal")
        self.assertEqual(res["verdict_reason"], "label_previous_day_unverified")
        self.assertEqual(res["nav_date"], "2026-12-04")
        self.assertEqual(self.count_on("2026-12-04"), 60)

    # ── 12. 晚间尾部延迟披露 ────────────────────────────────
    def test_tail_disclosure_deferred_then_filled_next_run(self):
        b = Batch(disclosed=30)
        self.seed(P2, b.d2)
        self.seed(P, b.d1)
        first = self.run_snapshot([D, P], b.rows, sha="sha-2130")
        self.assertEqual(first["verdict"], "unknown")
        self.assertEqual(self.count_on(D), 0)
        # §5.1/§5.3：次日运行仍只披露 30 只、标签落在上一交易日，两边命中各 50%
        # ⇒ 混合披露，不得整批写进 D（旧实现会把 30 只旧值当 D 的净值写进去）
        second = self.run_snapshot([D, P], b.rows, business_date="2026-12-10", sha="sha-0730")
        self.assertEqual(second["verdict"], "unknown")
        self.assertEqual(second["verdict_reason"], "ambiguous_mixed_disclosure")
        self.assertEqual(self.count_on(D), 0)
        # 真正全披露后（下一轮）才写
        b2 = Batch(disclosed=60)
        third = self.run_snapshot([D, P], b2.rows, business_date="2026-12-10", sha="sha-next")
        self.assertEqual(third["verdict"], "normal")
        self.assertEqual(self.count_on(D), 60)

    # ── 13. 同一 raw 重复处理幂等 ───────────────────────────
    def test_same_raw_twice_is_idempotent(self):
        b = Batch(disclosed=60)
        self.seed(P, b.d1)
        a = self.run_snapshot([D, P], b.rows, sha="sha-same")
        c = self.run_snapshot([D, P], b.rows, sha="sha-same")
        self.assertEqual(a["written"], 60)
        self.assertEqual(c["written"], 60)
        self.assertEqual(c["revisions"], 0)
        self.assertEqual(self.count_on(D), 60)

    # ── 14. 真实 12-09 16:30 事故形态 ───────────────────────
    def test_incident_shape_writes_no_phantom_rows(self):
        b = Batch(disclosed=0)
        self.seed(P2, b.d2)
        self.seed(P, b.d1)
        res = self.run_snapshot([D, P], b.rows, sha="3b558e01848a90b8")
        self.assertEqual(res["verdict"], "suspect")
        self.assertEqual(res["verdict_cur_ratio"], 1.0)
        self.assertEqual(self.count_on(D), 0)
        self.assertEqual(self.count_on(P), 60)

    # ── 15. 日频/周频/稀疏混合 ──────────────────────────────
    def test_mixed_cadence_sample_counts_only_comparable_rows(self):
        b = Batch(disclosed=0)
        self.seed(P2, b.d2)
        self.seed(P, b.d1)
        for i, r in enumerate(b.rows):
            if i % 3 == 0:          # 1/3 周频基金本轮没有当日值
                r["unit_nav"] = None
                r["prev_unit_nav"] = None
        res = self.run_snapshot([D, P], b.rows)
        self.assertEqual(res["verdict_sample"], 40)
        self.assertEqual(res["verdict"], "unknown")
        self.assertEqual(res["verdict_reason"], "insufficient_sample")

    # ── 16. 其他商业渠道同值不算日期证据 ────────────────────
    def test_other_vendor_rows_are_not_used_as_date_evidence(self):
        b = Batch(disclosed=0)
        self.seed(P2, b.d2)
        self.seed(P, b.d1)
        self.seed(D, b.d1, source="dj_nav")   # 另一渠道在 D 有同值行
        res = self.run_snapshot([D, P], b.rows)
        self.assertEqual(res["verdict"], "suspect")
        self.assertEqual(res["written"], 0)


if __name__ == "__main__":
    unittest.main()
