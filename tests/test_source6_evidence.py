"""Stage 6.3 §12.6：观测/事件/原始证据不可变性与幂等性测试（影子库，独立 sqlite）。"""
from __future__ import annotations

import os
import tempfile
import unittest

from fundana.source6 import obslog
from fundana.source6.contracts import ContractError, NavObservation
from fundana.source6.store import ShadowStore

AS_OF = "2026-12-08"


def obs(code="000003", nav="1.2345", date=AS_OF, source_id="tx_jj", vendor="tencent",
        at="2026-12-09T10:00:00+08:00", sha="b" * 64, value_kind="official_nav",
        evidence="upstream_business_date", quality="ok", official=False):
    return NavObservation(vendor=vendor, source_id=source_id, code=code, nav_date=date,
                          observed_at=at, raw_sha256=sha, unit_nav=float(nav),
                          date_evidence=evidence, quality=quality, is_official=official,
                          value_kind=value_kind)


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="s6ev-")
        self.store = ShadowStore(os.path.join(self.tmp, "shadow.db"))
        self.log = obslog.ObsLog(self.store.conn)

    def tearDown(self):
        self.store.close()

    def test_same_content_same_identity(self):
        a = self.log.append(obs())
        b = self.log.append(obs())
        self.assertEqual(a["obs_id"], b["obs_id"])
        self.assertFalse(b["inserted"])
        self.assertEqual(self.log.versions("tx_jj", "000003", AS_OF), 1)

    def test_value_change_is_new_row_not_overwrite(self):
        first = self.log.append(obs(nav="1.2345"))
        second = self.log.append(obs(nav="1.2400", at="2026-12-09T11:00:00+08:00"))
        self.assertTrue(second["inserted"])
        self.assertEqual(second["revision_of"], first["obs_id"])
        self.assertEqual(self.log.versions("tx_jj", "000003", AS_OF), 2)
        latest = self.log.latest("tx_jj", "000003", AS_OF)
        self.assertEqual(latest["unit_nav"], "1.24")

    def test_same_vendor_two_sources_not_collapsed(self):
        self.log.append(obs(source_id="em_pzd", vendor="eastmoney", nav="1.2345"))
        self.log.append(obs(source_id="em_lsjz", vendor="eastmoney", nav="1.2000"))
        self.assertEqual(self.log.versions("em_pzd", "000003", AS_OF), 1)
        self.assertEqual(self.log.versions("em_lsjz", "000003", AS_OF), 1)
        rows = self.log.latest_by_vendor("eastmoney", "000003")
        self.assertEqual(len(rows), 2)

    def test_fetch_event_per_request_raw_deduped(self):
        body = b"v_jj000003=...1.2345..."
        sha = __import__("hashlib").sha256(body).hexdigest()
        for i in range(2):
            self.log.record_fetch(source_id="TX-01", code="000003",
                                  url="https://qt.gtimg.cn/?q=jj000003",
                                  at="2026-12-09T10:0%d:00+08:00" % i,
                                  http_status=200, nbytes=len(body), raw_sha256=sha)
            self.store.put_raw(sha, source_id="TX-01", vendor="tencent", code="000003",
                               url="https://qt.gtimg.cn/?q=jj000003", body=body, path=None)
        events = self.store.conn.execute("SELECT COUNT(*) FROM fetch_event").fetchone()[0]
        raws = self.store.conn.execute("SELECT COUNT(*) FROM raw_object").fetchone()[0]
        self.assertEqual(events, 2)     # 每次请求都有事件
        self.assertEqual(raws, 1)       # 同内容 raw 只存一份

    def test_rejects_estimate_and_nan(self):
        with self.assertRaises(ContractError):
            obs(value_kind="estimate")
        with self.assertRaises(ContractError):
            NavObservation(vendor="tencent", source_id="tx_jj", code="000003",
                           nav_date=AS_OF, observed_at="2026-12-09T10:00:00+08:00",
                           raw_sha256="b" * 64, unit_nav=float("nan"),
                           date_evidence="upstream_business_date")

    def test_rejects_bad_date_and_short_sha(self):
        with self.assertRaises(ContractError):
            obs(date="2026-02-30")
        with self.assertRaises(ContractError):
            obs(sha="abc")

    def test_upstream_date_mismatch_cannot_be_ok(self):
        with self.assertRaises(ContractError):
            NavObservation(vendor="tencent", source_id="tx_jj", code="000003",
                           nav_date=AS_OF, observed_at="2026-12-09T10:00:00+08:00",
                           raw_sha256="b" * 64, unit_nav=1.2, upstream_date="2026-12-07",
                           date_evidence="upstream_business_date", quality="ok")


if __name__ == "__main__":
    unittest.main()
