# -*- coding: utf-8 -*-
"""Build stage617/forward_reconciliation.json (read-only forensics, no DB writes)."""
import json, os, subprocess, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))


def git(*a):
    try:
        return subprocess.check_output(["git", "-C", REPO] + list(a), text=True).strip()
    except Exception:
        return "unverified"


NOW = datetime.datetime.now().astimezone().isoformat(timespec="seconds")

SQL_201192 = ("SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c "
              "ON c.cohort_id = o.cohort_id WHERE c.created_at < '2026-12-12'")
SQL_224620 = ("SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c "
              "ON c.cohort_id = o.cohort_id JOIN forward_member m "
              "ON m.cohort_id = o.cohort_id AND m.fcode = o.fcode WHERE c.created_at < '2026-12-12'")
SQL_CUR = ("SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c "
           "ON c.cohort_id = o.cohort_id JOIN forward_member m "
           "ON m.cohort_id = o.cohort_id AND m.fcode = o.fcode")
SQL_A = ("SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c "
         "ON c.cohort_id = o.cohort_id WHERE o.status='matured' AND o.n_obs>0 "
         "AND date(c.business_date, '+' || o.horizon_days || ' days') <= date('2026-12-13') "
         "AND o.total_return_pct IS NOT NULL AND o.end_date > substr(c.business_date,1,10)")
SQL_A2 = ("SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id "
          "WHERE o.n_obs>0 AND date(c.business_date,'+'||o.horizon_days||' days') <= date('2026-12-13') "
          "AND o.end_date > substr(c.business_date,1,10)")
SQL_B = SQL_A + " AND c.is_revision=0"
SQL_AFORMAL = ("SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id "
               "JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode "
               "WHERE m.role='formal' AND o.status='matured' AND o.n_obs>0 "
               "AND date(c.business_date,'+'||o.horizon_days||' days') <= date('2026-12-13') "
               "AND o.total_return_pct IS NOT NULL AND o.end_date > substr(c.business_date,1,10)")

doc = {
 "stage": "6.17",
 "task": "F-105~F-109 前瞻（forward）统计去重、时间语义与输入留痕取证（只读）",
 "generated_at": NOW,
 "code_ref": {"repo": REPO, "head": git("rev-parse", "--short", "HEAD"),
              "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
              "local_app_yaml_code_version": "1.0.28",
              "note": "行号取自本地 checkout；镜像 fundana:1.0.28 内的 forward.py 未逐行 diff，行号可能有偏移（unverified）"},

 "inputs": {
  "db": "/app/var/db/fundana.db（容器 fundana-api，sqlite3 URI mode=ro，未用 immutable=1，保留 WAL 可见性）",
  "image": "fundana:1.0.28",
  "schema_version": "0067_projection_and_identity.sql",
  "containers": {"fundana-api": "healthy", "fundana-scheduler": "healthy"},
  "sampled_at": NOW,
  "today_cn": "2026-12-13",
  "max_nav_date": "2026-12-11",
  "publication": {"latest": "gen102 414f6da3… 2026-12-12T22:58:33", "previous": "gen101 fa61297b… 2026-12-12T13:03:13"},
  "probes": [
   {"script": "fwd_01_inventory.py", "purpose": "四表行数/分布/重复/扇出/台账盘点", "output": "fwd_01_inventory.json"},
   {"script": "fwd_02_maturity.py", "purpose": "201192/224620/23428 复现 + 成熟口径 A/A2/B + per-cohort 对账", "output": "fwd_02_maturity.json"},
   {"script": "fwd_03_time_semantics.py", "purpose": "时间戳分布、漂移样本、台账 transition", "output": "fwd_03_time_semantics.json"},
   {"script": "fwd_11_drift.py", "purpose": "漂移/值变化样本定量", "output": "fwd_11_drift.json"},
   {"script": "fwd_12_stock.py", "purpose": "stock 口径分母复核（非 revision cohort 的 revised/formal matured）", "output": "fwd_12_stock.py 输出即本文件 inventory.cross_checks"},
   {"script": "fwd_13_ddl.py", "purpose": "PRAGMA DDL/索引转储", "output": "fwd_13_ddl.json"},
   {"script": "build_forward_reconciliation.py", "purpose": "本 JSON 生成器（幂等，只写 stage617 目录）", "output": "forward_reconciliation.json"}
  ],
  "read_only_guarantee": "全部查询走 mode=ro；未执行任何 INSERT/UPDATE/DELETE/DDL/migration；未起新容器；未改生产代码。"
 },

 "schema": {
  "tables": {
   "forward_cohort": {
    "pk": ["cohort_id"],
    "indexes": {"sqlite_autoindex_forward_cohort_1": ["cohort_id"], "idx_forward_cohort_business": ["business_date", "is_revision"]},
    "columns": ["cohort_id TEXT PK", "run_id TEXT NOT NULL", "publication_id TEXT", "business_date TEXT NOT NULL",
                "source TEXT NOT NULL DEFAULT 'live'", "strategy_version TEXT", "formula_contract TEXT",
                "universe_count INTEGER", "investable_count INTEGER", "freeze_json TEXT", "created_at TEXT NOT NULL",
                "is_revision INTEGER NOT NULL DEFAULT 0", "revision_of TEXT"],
    "note": "formula_contract 只在 cohort 级；freeze_json 含 formula_contract/config_hash/code_version/frozen_at。"
   },
   "forward_member": {
    "pk": ["cohort_id", "fcode", "role", "matched_to"],
    "indexes": {"sqlite_autoindex_forward_member_1": ["cohort_id", "fcode", "role", "matched_to"], "idx_fmember_role": ["cohort_id", "role"]},
    "columns": ["cohort_id TEXT NOT NULL", "fcode TEXT NOT NULL", "role TEXT NOT NULL（formal|control_style|control_risk）",
                "matched_to TEXT NOT NULL DEFAULT ''", "style_code TEXT", "formal_score REAL"],
    "note": "PK 含 role 与 matched_to ⇒ 同一 (cohort,fcode) 可合法多行（control_risk 按被匹配的 formal 展开）；这不是脏数据，但下游按 (cohort,fcode) JOIN 必然扇出。"
   },
   "forward_observation": {
    "pk": ["cohort_id", "fcode", "horizon_days"],
    "indexes": {"sqlite_autoindex_forward_observation_1": ["cohort_id", "fcode", "horizon_days"]},
    "columns": ["cohort_id TEXT NOT NULL", "fcode TEXT NOT NULL", "horizon_days INTEGER NOT NULL",
                "status TEXT NOT NULL（matured|not_ready|unverifiable）", "start_date TEXT", "end_date TEXT",
                "n_obs INTEGER", "max_gap_days INTEGER", "start_lag_days INTEGER", "total_return_pct REAL",
                "annual_dec REAL", "mdd_dec REAL", "reason_code TEXT", "computed_at TEXT NOT NULL",
                "revision_no INTEGER（0065 新增）", "last_computed_at TEXT（0065 新增）"],
    "note": "**没有 observation_id 列**：唯一键就是三列 PK；字符串 observation_id=\"cid|fcode|h\" 只在 revision 表与代码里（forward.py:63-69）。"
   },
   "forward_observation_revision": {
    "pk": ["revision_id"],
    "indexes": {"sqlite_autoindex_forward_observation_revision_1": ["revision_id"],
                "idx_fwd_rev_obs": ["observation_id", "revision_no"], "idx_fwd_rev_same_day": ["observation_id", "computed_at"],
                "idx_fwd_rev_inputs": ["inputs_version"], "idx_fwd_rev_cohort": ["cohort_id", "computed_at"]},
    "columns": ["revision_id TEXT PK", "observation_id TEXT NOT NULL", "cohort_id TEXT", "fcode TEXT",
                "horizon_days INTEGER", "revision_no INTEGER NOT NULL DEFAULT 0", "is_initial INTEGER NOT NULL DEFAULT 0",
                "prev_status TEXT", "new_status TEXT", "prev_value TEXT（JSON）", "new_value TEXT（JSON）",
                "prev_return_pct REAL", "new_return_pct REAL", "inputs_version TEXT", "computed_at TEXT",
                "reason TEXT", "publication_id TEXT", "same_day_revision_of TEXT"],
    "note": "idx_fwd_rev_obs 是**非唯一**索引：库结构允许同一 (observation_id, revision_no) 多行；实际 0 重复是代码判定拦下的，不是约束拦下的。"
   }
  },
  "write_paths": [
   {"step": "create_cohort", "file": "fundana/forward.py:252-367",
    "detail": "formal 来自 screen_pick(board in bond_stable/bond_enhanced)（:262-267）；control_risk 每只 formal 取最近 3 只（:283,:298-310）→ 同一 control 代码按 matched_to 重复追加；control_style 按 (fcode,'control_style') 去重（:312-320）；写 member 用 INSERT OR REPLACE（:359-362）。"},
   {"step": "_write_observation", "file": "fundana/forward.py:134-163",
    "detail": "UPDATE/INSERT 当前值；值变化才写 computed_at（:148-149），last_computed_at 每次刷新（:145-146）。"},
   {"step": "record_revision", "file": "fundana/forward.py:166-249",
    "detail": "JUDGMENT_FIELDS=(status,total_return_pct,annual_dec,mdd_dec)（:60）；只有判断变化才写 revision（:201,:208,:220-221）；INSERT 台账 :233-246。"},
   {"step": "evaluate", "file": "fundana/forward.py:447-519",
    "detail": "members 无 DISTINCT（:484-485）；逐 member×horizon 调 _observe（:497-506）；counts[status]+=1 按 member 行累加（:506）；一次 cohort 共用一个 stamp（:494）。"},
   {"step": "summary", "file": "fundana/forward.py:534-628",
    "detail": "per cohort×horizon 执行 observation JOIN member（:566-569），status_counts/revised_observations 由扇出后的 rows 统计（:604-607）；matured_formal_total += f_stats['n']（:586-587）。"},
   {"step": "daily 调度", "file": "fundana/daily.py:1092-1102",
    "detail": "同一天先 evaluate(cohort_id=新 cohort, reason='cohort_freeze')，再 evaluate(due_only=True, reason='due_only_refresh') → 同一 cohort 当日被求值两次。"},
   {"step": "手工入口", "file": "fundana/cli.py:1866",
    "detail": "cmd_forward 直接 fwd.evaluate，不建 run 行（对应 12-11T22:00 无 run 却有 197,394 行被刷新）。"}
  ]
 },

 "inventory": {
  "cohorts": {"rows": 26, "distinct_cohort_id": 26, "is_revision": {"0": 25, "1": 1},
              "source": {"live": 26},
              "created_at_dist": {"2026-12-04": 3, "2026-12-08": 2, "2026-12-09": 1, "2026-12-10": 3, "2026-12-11": 1, "2026-12-12": 2},
              "business_date_range": ["2026-10-30", "2026-12-11"],
              "business_date_note": "business_date 是决策交易日，比 created_at 早一天（12-12 创建的两个 cohort business_date=2026-12-11）；成熟 target 一律从 business_date 起算，故 30d 的 target=2027-01-10。",
              "revision_cohort": {"cohort_id": "20261212T225733-screen-d8fcf4", "revision_of": "20261212T130215-screen-5606b7"}},
  "members": {"rows": 60645, "distinct_cohort_code": 54516, "distinct_fcode": 2878,
              "role_rows": {"control_style": 52378, "control_risk": 6129, "formal": 2138},
              "role_pairs": {"control_style": 52378, "control_risk": 4207, "formal": 2138},
              "combo_pairs": {"control_style_only": 48171, "control_style+control_risk": 4207, "formal_only": 2138}},
  "observations": {"rows": 218064, "distinct_pk": 218064,
                   "by_horizon_status": {"30d": {"matured": 24979, "not_ready": 29537},
                                          "90d": {"not_ready": 54516}, "180d": {"not_ready": 54516}, "365d": {"not_ready": 54516}},
                   "revision_no": {"0": 197394, "1": 20670},
                   "computed_at_range": ["2026-11-01T16:37:04+08:00", "2026-12-12T22:59:18+08:00"],
                   "last_computed_at_range": ["2026-12-11T22:00:14+08:00", "2026-12-12T22:59:19+08:00"],
                   "end_date_range": ["2026-11-27", "2026-12-11"],
                   "orphans": {"no_member": 0, "no_cohort": 0, "member_without_obs": 0}},
  "revisions": {"rows": 20670, "distinct_observation_id": 20670, "cohorts": 4,
                "reason": {"cohort_freeze": 18594, "due_only_refresh": 2076},
                "is_initial": {"1": 16872, "0": 3798},
                "transitions": {"null->not_ready": 16872, "not_ready->matured": 2076, "matured->matured": 1722},
                "same_day_revision_of": 0,
                "inputs_version": {"fa61297b…": 10512, "414f6da3…": 8436, "4fa375a5…": 1722},
                "stamps_per_cohort": {"20261112T073236-screen-34e360": {"n": 1722, "computed_at": "2026-12-11T22:00:28+08:00", "distinct_stamps": 1},
                                       "20261113T073226-screen-65c22a": {"n": 2076, "computed_at": "2026-12-12T13:04:00+08:00", "distinct_stamps": 1},
                                       "20261212T130215-screen-5606b7": {"n": 8436, "computed_at": "2026-12-12T13:03:57+08:00", "distinct_stamps": 1},
                                       "20261212T225733-screen-d8fcf4": {"n": 8436, "computed_at": "2026-12-12T22:59:18+08:00", "distinct_stamps": 1}}},
  "cross_checks": {
   "member_pairs_x4": 218064, "obs_rows": 218064, "grid_complete": True,
   "join_rows": 242580, "join_extra": 24516,
   "obs_nonrevision": 209628, "join_nonrevision": 233600, "join_extra_nonrevision": 23972,
   "stock_revised_nonrevision": 12234, "join_revised_nonrevision": 13197, "join_extra_revised": 963,
   "stock_formal_matured_nonrevision": 1440,
   "interpretation": "member×horizon 笛卡尔 = 218,064 = observation 行数 ⇒ 观测网格完整，201192/224620 的差全部来自 JOIN 扇出，不是缺行。"
  }
 },

 "duplicate_analysis": {
  "max_multiplicity": 39,
  "dup_pairs": 4207,
  "extra_rows": 6129,
  "dup_codes": 873,
  "multiplicity_dist": {"2": 3489, "3": 458, "4": 86, "5": 51, "6": 29, "7": 29, "8": 13, "9": 4, "10": 3,
                         "11": 8, "12": 3, "13": 8, "14": 1, "15": 4, "16": 3, "19": 2, "21": 2, "23": 6,
                         "28": 2, "29": 2, "39": 4},
  "examples_max": [{"cohort_id": "20261101T143258-screen-a4991b", "fcode": "003037", "rows": 39},
                   {"cohort_id": "20261101T143258-screen-a4991b", "fcode": "710301", "rows": 39},
                   {"cohort_id": "20261101T163244-screen-ac9b26", "fcode": "003037", "rows": 39},
                   {"cohort_id": "20261101T163244-screen-ac9b26", "fcode": "710301", "rows": 39}],
  "role_dist": {"control_risk_rows": 6129, "control_risk_pairs": 4207, "control_style_rows": 52378,
                "control_style_pairs": 52378, "formal_rows": 2138, "formal_pairs": 2138, "formal_dup_pairs": 0},
  "why_legal": "forward_member PK=(cohort_id,fcode,role,matched_to)（0011 DDL）；control_risk 为每只 formal 各挂一次，matched_to 不同 ⇒ 同一 (cohort,fcode) 多行合法。formal 无重复 pair（dup_pairs=0）。",
  "consequence": "任何以 (cohort_id,fcode) 关联 member 的查询都会按 control_risk 重数放大；observation 侧 (cohort,fcode,horizon) 唯一，放大只发生在上游 JOIN。"
 },

 "reproduced_numbers": {
  "201192": {"sql": SQL_201192, "reproduced": 201192, "current_same_sql": 218064,
             "delta": 16872,
             "explanation": "该数 = 24 个 created_at<'2026-12-12' 的 cohort 的 observation 行数；当前 26 个 cohort 多出的 16,872 = 12-12 新建两个 cohort（20261212T130215-screen-5606b7、20261212T225733-screen-d8fcf4）各 8,436 行。纯时间差，SQL 不变。"},
  "224620": {"sql": SQL_224620, "reproduced": 224620, "current_same_sql": 242580, "delta": 17960,
             "explanation": "= 201192 再 JOIN forward_member 的扇出行数。当前 242,580；差 17,960 = 16,872 行 + 新 cohort 自身扇出 1,088（两 cohort 各 +544）。"},
  "23428": {"sql": "224620 - 201192（同一 as-of 口径下的扇出增量）", "reproduced": 23428, "current_same_sql": 24516,
            "delta": 1088, "explanation": "纯扇出增量；当前 24,516。"},
  "current": {"observation_rows": 218064, "join_rows": 242580, "fanout_extra": 24516,
              "observation_rows_nonrevision": 209628, "join_rows_nonrevision": 233600, "fanout_extra_nonrevision": 23972,
              "matured_stock": 24979, "matured_join": 29162, "matured_join_extra": 4183,
              "member_rows": 60645, "member_pairs": 54516, "revision_rows": 20670},
  "alternative_cut": {"sql": "同上但改 WHERE o.computed_at < '2026-12-12'", "obs": 199116, "join": 222320, "delta": 23204,
                       "explanation": "用 computed_at 切会得到 199,116 而非 201,192：12-12 那轮重算把部分行 computed_at 前移，行被推出边界 ⇒ 该口径不可复现原始三数，as-of 必须用 cohort.created_at。"}
 },

 "maturity_definitions": {
  "A": {"name": "唯一成熟观测（含所有 cohort，按 (cohort,code,horizon) 去重）",
        "definition": "forward_observation 中 status='matured'、target=business_date+horizon<=今天、n_obs>0、total_return_pct 非空、end_date 晚于 cohort business_date（有后续净值）。因 observation PK 即 (cohort_id,fcode,horizon_days)，distinct 计数 = 行数。",
        "sql": SQL_A, "value": 24979,
        "breakdown": {"by_horizon": {"30": 24979}, "by_role_nonadditive": {"control_style": 23539, "control_risk": 2631, "formal": 1440}},
        "role_note": "按 role 拆不可加（合计 27,610 > 24,979）：4,207 对 (cohort,fcode) 同时具备 control_style 与 control_risk 两个身份。"},
  "A_literal_no_status": {"name": "题目字面口径（不要求 status='matured'）", "sql": SQL_A2, "value": 27050,
                          "gap_vs_A": 2071,
                          "gap_source": "2,065 行属 cohort 20261116T073231-screen-107e1d（business_date 2026-11-13，30d target=2026-12-13=今天，但 max_nav_date=2026-12-11 ⇒ reason_code=horizon_not_elapsed）；另 6 行 reason_code=insufficient_points_7<17（4 行）与 insufficient_points_12<17（2 行），分布在 20261101T143258-screen-a4991b（3）与 20261101T163244-screen-ac9b26（3）的慢披露基金。合计 2,071。",
                          "conclusion": "『到期日<=今天』必须与『已有净值覆盖到 target』分开：日历到期不等于可判定成熟。"},
  "B": {"name": "A 再限定正式 cohort（is_revision=0）", "sql": SQL_B, "value": 24979,
        "delta_vs_A": 0,
        "delta_source": "唯一 revision cohort（20261212T225733-screen-d8fcf4）成熟行数 = 0，故 B 与 A 相等；该维度当前不影响数字，但口径上必须保留（D-71）。"},
  "A_formal": {"name": "A 再限定 role='formal'（业务真正关心的样本）", "sql": SQL_AFORMAL, "value": 1440,
               "note": "与 /api/v1/forward/summary 的 matured_formal_observations=1,440 一致；formal 无重复 pair，故 JOIN 不改变该值。"},
  "recommended": "对外报『成熟正式观测』= A_formal=1,440（分母 2,138 formal×30d 观测）；『成熟观测（全 role）』= A=24,979，但必须注明按 role 不可加、且 1,722 条 matured 已被重算改值（见 F-107）。"
 },

 "time_semantics": {
  "columns": {
   "forward_observation": [
    {"col": "computed_at", "meaning": "当前值『产生/最后变化』的时刻；仅在判断字段变化时前移（forward.py:148-149）"},
    {"col": "last_computed_at", "meaning": "最后一次被重算的时刻，每次求值都刷新（forward.py:145-146）"},
    {"col": "start_date/end_date", "meaning": "本次观测窗口的首末净值日；随可用净值增长而漂移，不触发 computed_at"},
    {"col": "n_obs/max_gap_days/start_lag_days", "meaning": "窗口内净值点数/最大间隔/起始滞后；同样随重算漂移"},
    {"col": "revision_no", "meaning": "该 observation 的判断变更次数（0065）；0 = 从未变过"},
    {"col": "status/total_return_pct/annual_dec/mdd_dec", "meaning": "判断字段（JUDGMENT_FIELDS，forward.py:60），只有它们变化才留 revision"},
    {"col": "reason_code", "meaning": "not_ready 的原因（horizon_not_elapsed / insufficient_points / no_nav_after_cohort）"}
   ],
   "forward_observation_revision": [
    {"col": "computed_at", "meaning": "该次判断变化的批次时间戳（= 同一 cohort 一轮 evaluate 的 stamp，forward.py:494）"},
    {"col": "inputs_version", "meaning": "写入时传入的版本串，实际取值是 publication_id 或 run_id（forward.py:495），**不是输入指纹**"},
    {"col": "publication_id/reason/revision_no/is_initial/same_day_revision_of", "meaning": "发布关联、触发原因、序号、是否首次、同日修订链"},
    {"col": "prev_value/new_value", "meaning": "变更前后完整 payload JSON（含 n_obs/end_date/status/收益/回撤），是唯一能还原『当时看到的输入窗口』的地方"}
   ]
  },
  "drift_samples": {
   "category_1_nobs_end_date_drift_computed_at_frozen": {
    "count_all": 197394, "count_not_ready_end_date_advanced": 167319, "max_drift_days": 40,
    "samples": [
     {"observation_id": "20261101T143258-screen-a4991b|000015|90", "n_obs": 30, "end_date": "2026-12-11", "computed_at": "2026-11-01T16:37:04+08:00", "last_computed_at": "2026-12-11T22:00:14+08:00", "reason_code": "horizon_not_elapsed"},
     {"observation_id": "20261101T143258-screen-a4991b|000016|90", "n_obs": 29, "end_date": "2026-12-11", "computed_at": "2026-11-01T16:37:04+08:00", "last_computed_at": "2026-12-11T22:00:14+08:00", "reason_code": "horizon_not_elapsed"},
     {"observation_id": "20261101T143258-screen-a4991b|000015|180", "n_obs": 30, "end_date": "2026-12-11", "computed_at": "2026-11-01T16:37:04+08:00", "last_computed_at": "2026-12-11T22:00:14+08:00", "reason_code": "horizon_not_elapsed"},
     {"observation_id": "20261112T073236-screen-34e360|000070|30", "n_obs": 21, "end_date": "2026-12-11", "computed_at": "2026-12-11T07:43:42+08:00", "last_computed_at": "2026-12-11T22:00:28+08:00", "status": "matured", "total_return_pct": -0.4312138829},
     {"observation_id": "20261112T073236-screen-34e360|000084|30", "n_obs": 21, "end_date": "2026-12-11", "computed_at": "2026-12-11T07:43:42+08:00", "last_computed_at": "2026-12-11T22:00:28+08:00", "status": "matured", "total_return_pct": 0.1159147859},
     {"observation_id": "20261112T073236-screen-34e360|000128|30", "n_obs": 21, "end_date": "2026-12-11", "computed_at": "2026-12-11T07:43:42+08:00", "last_computed_at": "2026-12-11T22:00:28+08:00", "status": "matured", "total_return_pct": -0.0276099502}
    ],
    "conclusion": "computed_at 冻结但 n_obs/end_date 已前进（最大 40 天）⇒ 现有列可区分『值没变』与『重算过』，但无法还原『上次看到的是哪一天的净值窗口』。"
   },
   "category_2_computed_at_moved_but_value_unchanged": {
    "count": 0,
    "reason": "record_revision 仅在 JUDGMENT_FIELDS(status,total_return_pct,annual_dec,mdd_dec) 变化时写台账（forward.py:60,:201）；computed_at 也只在同一条件前移（:148-149）。因此『computed_at 变而经济值不变』在库内**不可能出现**，属于结构性不可观测，而非样本缺失。",
    "nearest_analogue": {"transition": "matured->matured", "rows": 1722,
                         "return_delta": {"min": -1.0038912215, "max": 0.4034022329, "avg_abs": 0.059645971, "n": 1722},
                         "identical_return_rows": 0,
                         "sample": {"observation_id": "20261112T073236-screen-34e360|001751|30",
                                    "prev": {"n_obs": 20, "end_date": "2026-12-10", "total_return_pct": -1.5792920098},
                                    "new": {"n_obs": 21, "end_date": "2026-12-11", "total_return_pct": -2.5831832313},
                                    "computed_at": "2026-12-11T22:00:28+08:00", "reason": "cohort_freeze"}}
   }
  },
  "can_distinguish": {
   "last_attempted": "部分：last_computed_at 给出最后一次重算时刻，但无次数、无历史，无法回答『重算了几次』。",
   "last_computed": "否：没有任何列记录『本次算出的值』——值没变时不落任何行，只有 last_computed_at 一个时间点。",
   "last_value_changed": "是：computed_at（列名 computed 与实际语义 value-changed 不一致，属命名误导）。",
   "gap": "缺 (a) 每次 attempt 的轻量记录或 touch_count；(b) 输入指纹（nav_as_of / input_hash / formula_contract / config_hash / code_version）在 observation 与 revision 上；(c) revision 表 (observation_id,revision_no) 的唯一约束（当前只有非唯一索引）。"
  }
 },

 "input_provenance": {
  "has_hash": {"forward_observation.formula_contract": False, "forward_observation.config_hash": False,
                "forward_observation.input_hash": False, "forward_observation.nav_as_of": False,
                "forward_observation_revision.formula_contract": False, "forward_observation_revision.config_hash": False,
                "forward_observation_revision.input_hash": False, "forward_observation_revision.nav_as_of": False,
                "forward_cohort.formula_contract": True, "forward_cohort.freeze_json.config_hash": True},
  "current_substitute": "inputs_version 只是 publication_id 或 run_id（forward.py:495），只能定位到发布批次，不能证明两次 evaluate 用了同一 nav 快照/同一公式；12-11T22:00 那轮甚至没有对应 run 行。",
  "minimal_new_columns": [
   {"table": "forward_observation", "col": "nav_as_of TEXT", "why": "本次求值实际用到的最大净值日（max(nav_date)），区分窗口漂移"},
   {"table": "forward_observation", "col": "input_hash TEXT", "why": "对 (fcode, 窗口内 nav_date, nav) 序列做 sha256，证明输入未变"},
   {"table": "forward_observation", "col": "formula_contract TEXT", "why": "行级公式版本，替代只看 cohort 级"},
   {"table": "forward_observation", "col": "last_attempt_at TEXT / touch_count INTEGER", "why": "区分『重算 N 次』与『只算过 1 次』"},
   {"table": "forward_observation_revision", "col": "input_hash / nav_as_of / formula_contract / config_hash / code_version", "why": "台账自证该次判断的输入与代码版本"}
  ],
  "insertion_points": [
   {"file": "fundana/forward.py:134-163", "what": "_write_observation 的 payload/cols 增加 nav_as_of/input_hash/formula_contract，并在每次 attempt 时刷新 last_attempt_at/touch_count（当前 :145-146 只刷 last_computed_at）"},
   {"file": "fundana/forward.py:233-246", "what": "record_revision 的 INSERT 列表增加 input_hash/nav_as_of/formula_contract/config_hash/code_version"},
   {"file": "fundana/forward.py:494-496", "what": "stamp/version 处同时取 nav_as_of 与 freeze_json 里的 formula_contract/config_hash（:334-339 已写入 cohort.freeze_json）"},
   {"file": "fundana/forward.py:252-367", "what": "create_cohort 已有 freeze_json（formula_contract/config_hash/code_version），只需在 _observe 调用链透传"},
   {"file": "fundana/migrations/0068_forward_input_provenance.sql", "what": "新增列 + (observation_id,revision_no) 唯一索引；需与 0067 之后编号衔接"}
  ],
  "duplicate_evaluate_traces": {
   "revisions_per_observation": {"max": 1, "dist": [{"k": 1, "n": 20670}]},
   "same_observation_same_day_multi_revision": 0,
   "cohorts_with_trail": 4, "stamps_per_cohort": 1,
   "run_stage_evidence": {"stage": "forward", "at": "2026-12-12T13:04:01+08:00",
                          "detail": {"cohort": "20261212T130215-screen-5606b7", "members": 2245, "matured": 0, "not_ready": 8980,
                                     "refresh_matured": 2300, "refresh_not_ready": 6,
                                     "refresh_skipped": {"horizon_not_due": 88, "already_matured": 26862}}},
   "conclusion": "同一天对同一 cohort 的两次 evaluate（daily.py:1092-1102：cohort_freeze + due_only_refresh）在台账里只留下 1 条 revision（因为第二次没有判断变化），因此『重复 evaluate』在库中**无痕迹**；唯一可观测的重复证据是 run_stage 里 members=2,245 / not_ready=8,980 而实际 observation 只有 2,109 / 8,436（+544 行 = member 重复被当成观测计数）。"
  }
 },

 "api_read_path": {
  "/api/v1/forward/summary": {
   "route": "fundana/api/server.py:270-271 → _forward（server.py:1368-1375）→ fundana/forward.py:summary（:534-628）",
   "stat_used": "matured_formal_observations = sum over cohort×horizon of formal+matured 计数（JOIN 后，:586-587,:622）；status_counts 与 revised_observations 直接由扇出 rows 统计（:604-607）",
   "live_response": {"cohorts": 25, "matured_formal_observations": 1440, "evidence_level": 2, "distinct_decision_months": 2, "rows": 100,
                     "sum_status_counts": {"matured": 29162, "not_ready": 204438, "total": 233600},
                     "sum_revised_observations": 13197,
                     "revisions_block": {"trail_available": True, "revision_rows": 20670, "revised_observations": 20670, "last_computed_at": "2026-12-12T22:59:18+08:00"},
                     "first_row_30d": {"cohort_id": "20261101T143258-screen-a4991b", "status_counts": {"matured": 2946, "not_ready": 3}},
                     "newest_row": {"cohort_id": "20261212T130215-screen-5606b7", "status_counts": {"not_ready": 2245}, "revised_observations": 2245}},
   "db_truth": {"status_counts_matured": 24979, "status_counts_not_ready": 184649, "rows_nonrevision": 209628,
                "revised_observations_nonrevision": 12234},
   "verdict": "不一致：matured 29,162 vs 24,979（+4,183）；总量 233,600 vs 209,628（+23,972）；revised 13,197 vs 12,234（+963）；revisions.last_computed_at 实为 MAX(revision.computed_at) 而非最后一次重算时刻。matured_formal_observations=1,440 与库一致（formal 无重复 pair）。"
  },
  "/api/v1/strategy/evidence": {
   "route": "fundana/api/server.py:296-297 → fundana/strategy_evidence.py:101-105（SELECT COUNT(*) FROM forward_observation WHERE status='matured'）→ :139 以 matured_cohorts 名义输出",
   "live_response": {"research.matured_cohorts": 24979, "research.total_observations": 218064, "research.forward_cohorts": 12,
                     "research.provenance": "asserted", "evidence_level": "LEVEL_2_FORWARD_INSUFFICIENT", "verdict": "INSUFFICIENT",
                     "formula_contract": "fundana-risk-2026.12.1", "strategy_version": "screen-bond-v11-2026.12.7"},
   "db_truth": {"matured_observation_rows": 24979, "distinct_cohorts": 26, "nonrevision_cohorts": 25},
   "verdict": "同名不同义：matured_cohorts 实为 matured **observation 行数**（24,979），cohort 数应为 25/26；forward_cohorts=12 与库内 26 也不一致（unverified 其取数口径）。"
  },
  "/api/v1/forward/cohorts": {"route": "不存在", "live_response": 404},
  "/api/v1/funds/{code}": {"route": "fundana/api/server.py:1620-1626（JOIN forward_cohort，不 JOIN member）", "verdict": "无扇出，口径正确"},
  "frontend": [
   {"file": "web/app.js:491", "what": "api('/forward/summary')"},
   {"file": "web/app.js:499", "what": "matured = d.matured_formal_observations || 0"},
   {"file": "web/app.js:501", "what": "累加 r.status_counts.not_ready（扇出值）"},
   {"file": "web/app.js:510", "what": "stat('成熟正式观测', matured)"},
   {"file": "web/app.js:535-543", "what": "每行『成熟 X · 未到期 Y』取自 status_counts"},
   {"file": "web/app.js:548,558", "what": "未到期汇总取 status_counts.not_ready"},
   {"file": "web/app.js:4334-4339", "what": "shadow-forward 取 status_counts.matured"}
  ],
  "downstream_consumers": [
   {"file": "fundana/screen/objective.py:48", "what": "matured = int(forward['matured_formal_observations'])（值正确，但依赖扇出后的 summary）"},
   {"file": "fundana/publish/gate.py:887", "what": "单独 COUNT(status='matured') 做 forward_not_ready warn（24,979，含 control role）"},
   {"file": "fundana/publish/gate.py:1495-1504", "what": "expected['matured_formal_observations'] 与 publication 对账（1,440）"},
   {"file": "fundana/publish/builder.py:551-554,637,765", "what": "写 diagnostics/forward_status.json"},
   {"file": "fundana/publish/report_v2.py:718,739,763,1017,1126,1158", "what": "报告引用 forward 统计"}
  ]
 },

 "root_causes": [
  {"finding": "F-105 JOIN 扇出",
   "file_line": "fundana/forward.py:566-569（消费点 :570-575、:586-587、:604-607）",
   "sql": "SELECT o.*, m.role FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE o.cohort_id=? AND o.horizon_days=?",
   "impact": "每条 observation 按 member 重数复制：当前 join 242,580 vs stock 218,064（+24,516，+11.2%）；非 revision cohort 233,600 vs 209,628（+23,972）。对外 status_counts matured 29,162 vs 24,979（+4,183，+16.7%）；revised_observations 13,197 vs 12,234（+963）。最坏 cohort 20261101T143258 单 horizon 从 9,268 行放大到 11,796（+27.3%），30d matured 2,314→2,946。matured_formal_observations 目前未被放大（formal 无重复 pair），属潜在风险而非现行错误。"},
  {"finding": "F-106 evaluate 重复计数",
   "file_line": "fundana/forward.py:484-485（members 无 DISTINCT）+ :497-506（counts 按 member 行累加）",
   "sql": "SELECT fcode, role FROM forward_member WHERE cohort_id=?  → for m in members: for h in due: _observe(...); counts[status]+=1",
   "impact": "同一 observation 被写多次、被计多次：run_stage 12-12T13:04:01 记 members=2,245 / not_ready=8,980，实际 observation 2,109 / 8,436（+544 = 2,245−2,109 的重数×4 horizon）。副作用：_series 按 member 行调用（60,645 次）而非唯一 code（54,516 次），多 6,129 次净值查询。因 _write_observation 是 UPSERT、record_revision 有变化门禁，重复写不产生重复行，所以库内看不到痕迹——问题只体现在日志/返回值与无谓 IO 上。"},
  {"finding": "F-107 matured 不是终值，且汇总未标注『可被重算』",
   "file_line": "fundana/forward.py:145-149（写戳规则）+ :60,:201（JUDGMENT_FIELDS 门禁）+ :545-546 注释自认 + :547-554（revisions 块）",
   "sql": "SELECT COUNT(*) FROM forward_observation_revision WHERE prev_status='matured' AND new_status='matured' → 1,722；return delta min −1.0038912215 / max +0.4034022329 / avg_abs 0.059645971",
   "impact": "1,722 条 matured 观测在 12-11T22:00 那轮被改值（占当时 matured 的 6.9%），单只最大回撤幅度 1.00 个百分点收益；前端仍把 matured 当定论展示，revisions.last_computed_at 给的是 MAX(computed_at)=22:59:18（来自新建 cohort），不是真正的最后重算时刻（22:59:19 / 22:00:42 等）。"},
  {"finding": "F-108 时间语义三义混用",
   "file_line": "fundana/forward.py:148-149（computed_at=值变化）+ :145-146（last_computed_at=每次重算）+ :550-554（last_computed_at=MAX(revision.computed_at)）",
   "sql": "SELECT COUNT(*) FROM forward_observation WHERE last_computed_at>computed_at → 197,394（matured 21,181 / not_ready 176,213）；end_date 晚于 computed_at 日期者 167,319，最大漂移 40 天",
   "impact": "三个字段名相同/相近但语义分别是 value-changed、last-attempted、last-revision-stamp；调用方无法从字段名判断，也无法回答『重算过几次』。缺 touch_count 与 per-attempt 记录。"},
  {"finding": "F-109 无输入指纹，无法自证同一输入",
   "file_line": "fundana/forward.py:233-246（revision INSERT 无 hash 列）+ :495（inputs_version=publication_id/run_id）+ :334-339（config_hash 只进 cohort.freeze_json）",
   "sql": "PRAGMA table_info(forward_observation_revision) → 无 input_hash / nav_as_of / formula_contract / config_hash / code_version",
   "impact": "同一 cohort 两次 evaluate（daily.py:1092-1102）是否用了同一 nav 快照无法证明；12-11T22:00 那轮连 run 行都没有（cli.py:1866 不建 run），却改了 1,722 条 matured 值。审计只能靠 prev_value/new_value 里的 n_obs/end_date 反推输入窗口。"}
 ],

 "limits": [
  "只读快照：所有数字为 " + NOW + " 的采样值，库每日变动；同一 SQL 明天会不同（文中已区分 reproduced / current）。",
  "行号取自本地 checkout（HEAD=" + git("rev-parse", "--short", "HEAD") + "）；镜像 fundana:1.0.28 内 forward.py 未逐行 diff，行号可能偏移，标注 unverified。",
  "『computed_at 变而经济值未变』在库内必然为 0（写入门禁决定），属结构性不可观测，不能推断为『生产未发生』。",
  "无历史 n_obs 快照：漂移结论由 end_date 与 computed_at 的日期比较 + last_computed_at 推出，未还原逐次窗口。",
  "forward_cohorts=12（/api/v1/strategy/evidence）与库内 26 的口径差异未定位到具体 SQL（unverified）。",
  "未执行任何写操作、migration、容器重建；未验证修复后行为。"
 ]
}

out = os.path.join(HERE, "forward_reconciliation.json")
with open(out, "w", encoding="utf-8") as f:
    json.dump(doc, f, ensure_ascii=False, indent=1)
print(out, os.path.getsize(out))
