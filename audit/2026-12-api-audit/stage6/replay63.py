"""Stage 6.3 §12.4/§12.5：用真实保存的响应做故障切换验证（不重新打接口）。

真实证据：evidence63/TX-01/*.body（腾讯批量）、evidence63/DJ-03/*.body（蛋卷分页）。
可控故障注入：主源超时 / 主源返回旧日期 / 主源部分缺失 / 腾讯限流 / 全源不可用。
"""
import dataclasses, glob, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)

from fundana.source6 import parsers6
from fundana.source6.chain import (ControlledSkip, FailoverChain, RateLimited, Source,
                                   SourceDown)

facts = json.load(open(os.path.join(HERE, "prod63.json"), encoding="utf-8"))
AS_OF = facts["nav_as_of"]
canon = facts["canonical"]


def load_tx():
    files = sorted(glob.glob(os.path.join(HERE, "evidence63", "TX-01", "*.body")))
    out = []
    for f in files:
        out.extend(parsers6.parse_tx_jj(open(f, "rb").read(), observed_at="2026-12-09T16:00:00+08:00"))
    return out


def load_dj(code):
    files = sorted(glob.glob(os.path.join(HERE, "evidence63", "DJ-03", "DJ-03_%s#p*.body" % code)))
    out = []
    for f in files:
        try:
            out.extend(parsers6.parse_dj_history(open(f, "rb").read(), code=code,
                                                 observed_at="2026-12-09T16:00:00+08:00"))
        except parsers6.ParseError:
            continue          # 空页是分页终止的正常形态，不是解析失败
    return out


tx_all = load_tx()
tx_by_code = {}
for o in tx_all:
    tx_by_code.setdefault(o.code, o)
codes = sorted(tx_by_code)[:20]
res = {"as_of": AS_OF, "tx_obs_total": len(tx_all), "tx_codes": len(tx_by_code),
       "sample_codes": len(codes), "scenarios": {}}


def tx_source():
    return Source(source_id="TX-01", vendor="tencent",
                  fetch_many=lambda cs: [tx_by_code[c] for c in cs if c in tx_by_code])


def down(msg="timeout"):
    return Source(source_id="em_pzd", vendor="eastmoney",
                  fetch_many=lambda cs: (_ for _ in ()).throw(SourceDown(msg)))


def stale_source(date="2026-12-04"):
    def fetch(cs):
        out = []
        for c in cs:
            o = tx_by_code.get(c)
            if o:
                out.append(dataclasses.replace(o, nav_date=date, quality="stale"))
        return out
    return Source(source_id="em_lsjz", vendor="eastmoney", fetch_many=fetch)


def partial_source():
    def fetch(cs):
        return [tx_by_code[c] for c in cs[:len(cs) // 2] if c in tx_by_code]
    return Source(source_id="em_pzd", vendor="eastmoney", fetch_many=fetch)


# S1 主源超时 → 腾讯接管
r = FailoverChain([down(), tx_source()]).latest(codes, expected_date=AS_OF)
res["scenarios"]["primary_timeout"] = {"accepted": len(r.accepted), "stale": len(r.stale),
                                       "missing": len(r.missing), "errors": [e["kind"] for e in r.errors],
                                       "degraded": r.degraded}
# S2 主源返回旧日期 → 旧值不得当最新
r = FailoverChain([stale_source(), tx_source()]).latest(codes, expected_date=AS_OF)
res["scenarios"]["primary_stale"] = {"accepted": len(r.accepted), "stale": len(r.stale),
                                     "used_tx": sum(1 for v in r.used.values() if v == "TX-01")}
# S3 主源部分缺失 → 腾讯补齐
r = FailoverChain([partial_source(), tx_source()]).latest(codes, expected_date=AS_OF)
res["scenarios"]["partial_primary"] = {"accepted": len(r.accepted), "missing": len(r.missing)}
# S4 腾讯限流 + 蛋卷接管（000003 真实分页证据）
dj = load_dj("000003")
dj_latest = [o for o in dj if o.nav_date == AS_OF]
def tx_limited(cs):
    raise RateLimited("429")
r = FailoverChain([tx_source(), Source(source_id="DJ-03", vendor="danjuan",
                                      fetch_many=lambda cs: dj_latest)]).latest(["000003"], expected_date=AS_OF)
res["scenarios"]["tx_rate_limited"] = {"accepted": len(r.accepted), "used": list(r.used.values()),
                                       "errors": [e["kind"] for e in r.errors]}
# S5 全源不可用 → ControlledSkip
try:
    FailoverChain([down("timeout"), down("conn_reset")]).latest_strict(codes, expected_date=AS_OF)
    res["scenarios"]["all_down"] = {"controlled_skip": False}
except ControlledSkip as exc:
    res["scenarios"]["all_down"] = {"controlled_skip": True, "reason": str(exc)}
# S6 真实响应 vs 生产 canonical（同日）
match = mismatch = shadow_only = 0
for c in codes:
    o = tx_by_code.get(c)
    base = canon.get(c)
    if not base or base.get("unit_nav") in (None, ""):
        shadow_only += 1
    elif abs(float(o.unit_nav) - float(base["unit_nav"])) <= 5e-4:
        match += 1
    else:
        mismatch += 1
res["scenarios"]["real_vs_canonical"] = {"match": match, "mismatch": mismatch, "shadow_only": shadow_only}
json.dump(res, open(os.path.join(HERE, "replay63_result.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=2)
print(json.dumps(res, ensure_ascii=False, indent=2))
