"""stage4 五项统计（最终版）：只读。新语义 = pair_kind 非空；旧 legacy = pair_kind 为空。
口径：
  可比 = status IN (pass,soft,mismatch) 且 basis 有效为 same_day（旧行 basis 空 -> summarize 回退 same_day）
  同源/跨源一致率 = pass / 可比
  日期异常率 = (date_shift+stale+undetermined)/unit_nav 总行（旧行等价物 date_lag 另列）
  可比覆盖率 = basis='same_day' 行 / unit_nav 总行
  无法验证 = (missing,missing_a,missing_b,undetermined)/unit_nav 总行；旧行 basis 列字面 NULL 另列
"""
import sqlite3, json
c=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); c.row_factory=sqlite3.Row
MAXD=c.execute("SELECT MAX(business_date) FROM nav_cross_check WHERE field IN ('unit_nav','growth_pct')").fetchone()[0]
CUT=c.execute("SELECT date(?,'-29 days')",(MAXD,)).fetchone()[0]
print("MAXD",MAXD,"CUT30",CUT)

def run(where, legacy, window):
    w=" AND business_date>=?" if window else ""
    a=(CUT,) if window else ()
    rows=[dict(r) for r in c.execute("SELECT status,COUNT(*) n FROM nav_cross_check WHERE "+where+w+" GROUP BY 1",a)]
    st={r["status"]:r["n"] for r in rows}; total=sum(st.values())
    if legacy:
        pk="(CASE WHEN (source_a='em_status_snapshot' AND source_b='em_nav_snapshot') OR source_a=source_b THEN 'same_source' ELSE 'cross_source' END)"
        basis="(CASE WHEN basis IS NULL AND status IN ('pass','soft','mismatch') THEN 'same_day' ELSE COALESCE(basis,'') END)"
    else:
        pk="pair_kind"; basis="COALESCE(basis,'')"
    out={"total":total,"by_status":st}
    for kind in ("same_source","cross_source"):
        r=dict(c.execute("SELECT COUNT(*) comp,"
            " SUM(CASE WHEN status='pass' THEN 1 ELSE 0 END) pass,"
            " SUM(CASE WHEN status='soft' THEN 1 ELSE 0 END) soft,"
            " SUM(CASE WHEN status='mismatch' THEN 1 ELSE 0 END) mis"
            " FROM nav_cross_check WHERE "+where+w+" AND "+pk+"=? AND "+basis+"='same_day'"
            " AND status IN ('pass','soft','mismatch')",(*a,kind)).fetchone())
        out[kind]=r
        out[kind]["ratio"]=r["pass"]/r["comp"] if r["comp"] else None
    out["date_issue"]=sum(st.get(k,0) for k in ("date_shift","stale","undetermined"))
    out["date_ratio"]=out["date_issue"]/total if total else None
    out["date_lag_legacy"]=st.get("date_lag",0)
    out["coverage_rows"]=c.execute("SELECT COUNT(*) FROM nav_cross_check WHERE "+where+w+" AND "+basis+"='same_day'",a).fetchone()[0]
    out["coverage"]=out["coverage_rows"]/total if total else None
    out["unverifiable"]=sum(st.get(k,0) for k in ("missing","missing_a","missing_b","undetermined"))
    out["unverifiable_ratio"]=out["unverifiable"]/total if total else None
    out["basis_null"]=c.execute("SELECT COUNT(*) FROM nav_cross_check WHERE "+where+w+" AND basis IS NULL",a).fetchone()[0]
    out["basis_null_ratio"]=out["basis_null"]/total if total else None
    return out

res={}
for name,where,legacy in (("new","field='unit_nav' AND pair_kind IS NOT NULL",False),
                          ("legacy","field='unit_nav' AND pair_kind IS NULL",True)):
    for win,flag in (("30d",True),("all",False)):
        k=name+"_"+win; res[k]=run(where,legacy,flag)
        print(k,json.dumps(res[k],ensure_ascii=False))
print("\n== 汇总表 ==")
for k,v in res.items():
    print("%-11s total=%6d same=%s/%s(%.4f) cross=%s/%s date=%d(%.4f) cov=%.4f unver=%d(%.4f) basisNull=%.4f"%(
        k,v["total"],v["same_source"]["pass"],v["same_source"]["comp"],v["same_source"]["ratio"] or 0,
        v["cross_source"]["pass"],v["cross_source"]["comp"],v["date_issue"],v["date_ratio"] or 0,
        v["coverage"],v["unverifiable"],v["unverifiable_ratio"],v["basis_null_ratio"]))
