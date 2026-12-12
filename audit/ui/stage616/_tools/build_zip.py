"""Stage 6.16 UI 截图包构建器：把 deployed/ 下的真实部署版截图打成可交付 ZIP。"""
import hashlib
import json
import os
import time
import zipfile
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEPLOYED = os.path.join(ROOT, 'deployed')
TOOLS = os.path.join(ROOT, '_tools')
ZIP_PATH = os.path.join(ROOT, 'ui_screenshots_stage616.zip')
FACTS = os.path.join(TOOLS, 'capture616_facts.json')

GIT_SHA = 'ceb476c'
APP_VERSION = '1.0.28'
IMAGE_ID = 'sha256:6a7888ff0788c292a35e7f85dd83407b0837dd5381fd02e8e42f13271b027dc3'
PUBLICATION = '414f6da355584fa7be935d61eb20e5ff (generation 102, nav 2026-12-11)'
ENVIRONMENT = 'docker compose: fundana-api/fundana-scheduler on fundana:1.0.28, http://127.0.0.1:8091'

SHOT_META = [
    ('j01_overview.png', '#/overview', {'w': 1440, 'h': 900}, '概览：发布冻结信息、覆盖率与门禁状态', ['F01']),
    ('j02_rankings_stable.png', '#/rankings?board=bond_stable', {'w': 1440, 'h': 900}, '稳健榜 36 行：35 列、可申购列、对比与星标入口', ['F02', 'F03']),
    ('j03_rankings_filter_007.png', '#/rankings?board=bond_stable&q=007', {'w': 1440, 'h': 900}, '榜单关键字筛选（q=007 → 3 行）', ['F03']),
    ('j04_fund_472007_overview.png', '#/fund/472007', {'w': 1440, 'h': 900}, '基金详情概览：6 个页签与关键指标', ['F04']),
    ('j05_fund_472007_holdings.png', '#/fund/472007（持仓与费用）', {'w': 1440, 'h': 900}, '持仓与费用：债券持仓 44.75% 环图与「占净值合计」说明', ['F04']),
    ('j06_compare_bar_two.png', '#/rankings?board=bond_stable（勾选 2 只）', {'w': 1440, 'h': 900}, '对比栏：已选 2/3 与「去对比」入口', ['F05']),
    ('j07_compare_two.png', '#/compare?codes=472007,007616', {'w': 1440, 'h': 900}, '两只对比结果', ['F05']),
    ('j08_compare_three.png', '#/compare?codes=472007,007616,007227', {'w': 1440, 'h': 900}, '三只对比：2 张表 23 行', ['F05']),
    ('j09_watchlist.png', '#/watchlist', {'w': 1440, 'h': 900}, '自选页：4 只，含可申购与家族规模列', ['F06']),
    ('j10_rankings_csv.png', '#/rankings?board=bond_stable（导出 CSV）', {'w': 1440, 'h': 900}, '导出入口（浏览器下载未落盘，见 README 限制）', ['F10']),
    ('j11_forward.png', '#/forward', {'w': 1440, 'h': 900}, '前瞻跟踪页', ['F07']),
    ('j12_quality.png', '#/quality', {'w': 1440, 'h': 900}, '数据质量页', ['F08']),
    ('j13_api_health.png', '#/api-health', {'w': 1440, 'h': 900}, 'API 健康页：21 接口、总成功率 82.29%、p95 718ms', ['F09']),
    ('j14_rankings_mobile_390.png', '#/rankings?board=bond_stable', {'w': 390, 'h': 844}, '移动视图 390×844，无横向溢出', ['F02']),
]

VIEWS = ['overview', 'rankings', 'compare', 'locked', 'fund', 'database', 'watchlist', 'runs',
         'diagnostics', 'research', 'report', 'tracker', 'forward', 'quality', 'api-health', 'alerts']

FEATURES = [
    {'feature_id': 'F01', 'name': '概览与发布冻结', 'route': '#/overview', 'screenshots': ['j01_overview.png'], 'api': ['/api/v1/overview']},
    {'feature_id': 'F02', 'name': '榜单浏览', 'route': '#/rankings?board=<board>', 'screenshots': ['j02_rankings_stable.png', 'j14_rankings_mobile_390.png'], 'api': ['/api/v1/rankings']},
    {'feature_id': 'F03', 'name': '榜单筛选与搜索', 'route': '#/rankings?board=<board>&q=<kw>', 'screenshots': ['j02_rankings_stable.png', 'j03_rankings_filter_007.png'], 'api': ['/api/v1/rankings']},
    {'feature_id': 'F04', 'name': '基金详情与持仓费用', 'route': '#/fund/<code>', 'screenshots': ['j04_fund_472007_overview.png', 'j05_fund_472007_holdings.png'], 'api': ['/api/v1/funds/<code>', '/api/v1/funds/<code>/holdings']},
    {'feature_id': 'F05', 'name': '多只对比', 'route': '#/compare?codes=a,b,c', 'screenshots': ['j06_compare_bar_two.png', 'j07_compare_two.png', 'j08_compare_three.png'], 'api': ['/api/v1/compare']},
    {'feature_id': 'F06', 'name': '自选与星标', 'route': '#/watchlist', 'screenshots': ['j09_watchlist.png'], 'api': ['/api/v1/watchlist']},
    {'feature_id': 'F07', 'name': '前瞻跟踪', 'route': '#/forward', 'screenshots': ['j11_forward.png'], 'api': ['/api/v1/forward']},
    {'feature_id': 'F08', 'name': '数据质量', 'route': '#/quality', 'screenshots': ['j12_quality.png'], 'api': ['/api/v1/quality']},
    {'feature_id': 'F09', 'name': 'API 健康', 'route': '#/api-health', 'screenshots': ['j13_api_health.png'], 'api': ['/api/v1/api-health']},
    {'feature_id': 'F10', 'name': '榜单 CSV 导出', 'route': '#/rankings?board=<board>&fmt=csv', 'screenshots': ['j10_rankings_csv.png'], 'api': ['/api/v1/rankings?fmt=csv']},
]

JOURNEYS = [
    {'id': 'J1', 'title': '榜单首页（桌面）', 'steps': ['打开 #/rankings?board=bond_stable', '读取表头 35 列、36 行、可申购列位置'], 'evidence': {'rows': 36, 'cols': 35, 'cmp_checkboxes': 36, 'star_buttons': 36, 'buyable_col_index': 31, 'first_row': '472007 汇添富利率债'}, 'shots': ['j02_rankings_stable.png']},
    {'id': 'J2', 'title': '搜索 007 并保留筛选', 'steps': ['在 #q 输入 007', '点击「筛选」触发 applyFilters()'], 'evidence': {'q': '007', 'rows': 3, 'hash': '#/rankings?board=bond_stable'}, 'shots': ['j03_rankings_filter_007.png']},
    {'id': 'J3', 'title': '详情页页签', 'steps': ['#/fund/472007', '读取页签列表'], 'evidence': {'tabs': ['概览', '决策', '业绩与净值', '风险与因子', '持仓与费用', '经理与档案']}, 'shots': ['j04_fund_472007_overview.png', 'j05_fund_472007_holdings.png']},
    {'id': 'J4', 'title': '持仓单期与环图', 'steps': ['进入「持仓与费用」', '读取环图中心值与说明'], 'evidence': {'bond_alloc_pct': 44.75, 'rate_pct': 37.76, 'other_pct': 6.99, 'n_holdings': 5, 'note': '中心数值是明细占净值合计，不是 100%'}, 'shots': ['j05_fund_472007_holdings.png']},
    {'id': 'J5', 'title': '对比 2 只 / 3 只', 'steps': ['榜单勾选 2 只 → 对比栏', '再加 1 只 → 三只对比'], 'evidence': {'compare_bar_selected': 2, 'two': True, 'three_tables': 2, 'three_rows': 23, 'hash': '#/compare?codes=472007,007616,007227'}, 'shots': ['j06_compare_bar_two.png', 'j07_compare_two.png', 'j08_compare_three.png']},
    {'id': 'J6', 'title': '星标与自选', 'steps': ['详情页点击星标（本次点击为取消：472007 自 6.15 起已在自选中）', '打开自选页'], 'evidence': {'starred_code': '472007', 'watchlist_rows': 4, 'watchlist_codes': ['004401', '485119', '000003', '000032']}, 'shots': ['j09_watchlist.png']},
    {'id': 'J7', 'title': 'CSV 导出', 'steps': ['点击导出', '服务端 GET /api/v1/rankings?board=bond_stable&fmt=csv'], 'evidence': {'browser_download': 'not_landed', 'server_csv': 'downloads/rankings.csv', 'server_csv_rows': 37, 'content_type': 'text/csv', 'disposition': 'attachment'}, 'shots': ['j10_rankings_csv.png']},
    {'id': 'J8', 'title': '移动视图 390×844', 'steps': ['视口 390×844 打开榜单'], 'evidence': {'inner_width': 390, 'scroll_width': 390, 'rows': 3}, 'shots': ['j14_rankings_mobile_390.png']},
    {'id': 'J9', 'title': '前瞻 / 质量 / API 健康', 'steps': ['依次打开 #/forward、#/quality、#/api-health'], 'evidence': {'api_health': {'interfaces': 21, 'success_rate': '82.29%', 'p95_ms': 718, 'window': '7 天'}}, 'shots': ['j11_forward.png', 'j12_quality.png', 'j13_api_health.png']},
]

README = '''# Fundana Stage 6.16 UI 截图包

- 应用版本：1.0.28（镜像 {image}）
- Git：{sha}
- 发布基线：{pub}
- 环境：{env}
- 截图时间：2026-12-13 01:01–01:02（Asia/Shanghai），由 CDP 脚本 capture616.mjs 在真实部署容器上拍摄
- 截图数量：14；视口 1440×900（桌面 13 张）+ 390×844（移动 1 张）

## 结构

- screenshot_index.json：逐图元数据（archive_relative_path / source_path / route / viewport / capture_time / git_sha / image_id / app_version / publication / environment / feature_ids / bytes / sha256）
- route_inventory.json：前端 16 个视图路由
- feature_entry_matrix.json：10 个功能 → 入口路由 → 截图 → API
- user_journeys.json：J1–J9 用户路径与断言证据
- screenshots/：PNG 原图

## 已知限制（照实记录，不修饰）

1. **浏览器下载未落盘**：点击导出后 CDP 的 Page.setDownloadBehavior 未生效，downloads/ 为空；CSV 证据改用服务端同一接口的响应（downloads/rankings.csv，37 行、text/csv、attachment）。
2. **星标本次为取消操作**：472007 在 Stage 6.15 已加入自选，本次点击把它移除，因此自选页 4 行；「新增星标 → 出现在自选」这一路径本轮未重新验证。
3. j05 的持仓环图分母是**已披露明细的占净值合计**（44.75%），不是全仓集中度；这是披露口径，不是缺陷。
'''

def sha256_of(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()

def main():
    facts = {}
    if os.path.exists(FACTS):
        with open(FACTS, 'r', encoding='utf-8') as fh:
            facts = json.load(fh)
    captured = facts.get('captured_at')
    index = []
    for name, route, vp, note, feats in SHOT_META:
        src = os.path.join(DEPLOYED, name)
        if not os.path.exists(src):
            raise SystemExit('missing screenshot: %s' % src)
        st = os.stat(src)
        index.append({
            'archive_relative_path': 'screenshots/' + name,
            'source_path': 'audit/ui/stage616/deployed/' + name,
            'route': route,
            'viewport': {'width': vp['w'], 'height': vp['h']},
            'capture_time': datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).astimezone().isoformat(),
            'captured_at_session': captured,
            'git_sha': GIT_SHA,
            'image_id': IMAGE_ID,
            'app_version': APP_VERSION,
            'publication': PUBLICATION,
            'environment': ENVIRONMENT,
            'feature_ids': feats,
            'note': note,
            'bytes': st.st_size,
            'sha256': sha256_of(src),
        })
    payload = {
        'README.md': README.format(image=IMAGE_ID, sha=GIT_SHA, pub=PUBLICATION, env=ENVIRONMENT),
        'screenshot_index.json': json.dumps({'generated_at': datetime.now().astimezone().isoformat(),
                                             'app_version': APP_VERSION, 'git_sha': GIT_SHA,
                                             'publication': PUBLICATION, 'images': index},
                                            ensure_ascii=False, indent=1),
        'route_inventory.json': json.dumps({'views': VIEWS, 'count': len(VIEWS),
                                            'source': 'web/app.js:1081 const VIEWS'}, ensure_ascii=False, indent=1),
        'feature_entry_matrix.json': json.dumps({'features': FEATURES, 'count': len(FEATURES)}, ensure_ascii=False, indent=1),
        'user_journeys.json': json.dumps({'journeys': JOURNEYS, 'count': len(JOURNEYS)}, ensure_ascii=False, indent=1),
    }
    if os.path.exists(ZIP_PATH):
        os.remove(ZIP_PATH)
    with zipfile.ZipFile(ZIP_PATH, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for name, text in payload.items():
            zf.writestr(name, text.encode('utf-8'))
        for name, _route, _vp, _note, _feats in SHOT_META:
            zf.write(os.path.join(DEPLOYED, name), 'screenshots/' + name)
        csv_path = os.path.join(ROOT, 'downloads', 'rankings.csv')
        if os.path.exists(csv_path):
            zf.write(csv_path, 'downloads/rankings.csv')
    with zipfile.ZipFile(ZIP_PATH) as zf:
        bad = zf.testzip()
        if bad:
            raise SystemExit('zip corrupt at %s' % bad)
        names = zf.namelist()
    size = os.path.getsize(ZIP_PATH)
    print(json.dumps({'zip': ZIP_PATH, 'bytes': size, 'entries': len(names),
                      'testzip': 'ok', 'images': len(index)}, ensure_ascii=False))
    if size > 100 * 1024 * 1024:
        raise SystemExit('zip exceeds 100MB, needs split')

if __name__ == '__main__':
    main()
