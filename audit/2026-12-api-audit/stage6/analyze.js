
const fs = require('fs');
const path = require('path');
const RAW = path.join(__dirname, '_raw');
const rd = (f) => JSON.parse(fs.readFileSync(path.join(RAW, f.endsWith('.txt') ? f : f + '.txt'), 'utf8'));
const pairs = [
  { be: '213907', fr: '213007' }, { be: '000108', fr: '000107' },
  { be: '001002', fr: '001001' }, { be: '051011', fr: '050011' },
  { be: '041009', fr: '040009' },
];
const out = [];
for (const p of pairs) {
  const o = { be: p.be, fr: p.fr };
  // backend nav
  let items = [];
  const pages = [];
  for (const pg of [1,2,3]) {
    try {
      const j = rd('be_' + p.be + '_nav_p' + pg);
      const it = (j.data && j.data.items) || [];
      pages.push({ page: pg, rows: it.length, total_items: j.data ? j.data.total_items : null, total_pages: j.data ? j.data.total_pages : null, rc: j.result_code });
      if (pg === 1) items = it;
    } catch (e) { pages.push({ page: pg, err: String(e.message) }); }
  }
  o.be_pages = pages;
  o.be_rows = items.length;
  o.be_range = items.length ? [items[items.length-1].date, items[0].date] : null;
  o.be_sample = items.slice(0,2).concat(items.slice(-1));
  // front nav page1
  let fit = [];
  try { fit = (rd('fr_' + p.fr + '_nav_p1').data || {}).items || []; } catch(e) {}
  o.fr_rows_p1 = fit.length;
  o.fr_range_p1 = fit.length ? [fit[fit.length-1].date, fit[0].date] : null;
  o.fr_total = (() => { try { return rd('fr_' + p.fr + '_nav_p1').data.total_items; } catch(e) { return null; } })();
  // compare overlapping dates
  const fm = new Map(fit.map(x => [x.date, x]));
  let cmp = 0, diff = 0, missing = 0, diffSamples = [];
  for (const b of items) {
    const f = fm.get(b.date);
    if (!f) { missing++; continue; }
    cmp++;
    if (String(b.nav) !== String(f.nav)) { diff++; if (diffSamples.length < 5) diffSamples.push({ date: b.date, be: b.nav, fr: f.nav }); }
  }
  o.overlap_compared = cmp; o.nav_diff_count = diff; o.nav_missing_in_front_p1 = missing; o.nav_diff_samples = diffSamples;
  // value vs nav in front series (is value acc_nav?)
  let vdiff = 0, vSamples = [];
  for (const f of fit) { if (String(f.nav) !== String(f.value)) { vdiff++; if (vSamples.length < 3) vSamples.push({ date: f.date, nav: f.nav, value: f.value }); } }
  o.fr_nav_vs_value_diff = vdiff; o.fr_value_samples = vSamples;
  let bvdiff = 0, bvSamples = [];
  for (const b of items) { if (String(b.nav) !== String(b.value)) { bvdiff++; if (bvSamples.length < 3) bvSamples.push({ date: b.date, nav: b.nav, value: b.value }); } }
  o.be_nav_vs_value_diff = bvdiff; o.be_value_samples = bvSamples;
  o.be_keys = items.length ? Object.keys(items[0]) : [];
  // info
  for (const role of ['be','fr']) {
    const code = role === 'be' ? p.be : p.fr;
    try {
      const j = rd(role + '_' + code + '_info');
      o[role + '_info'] = j.data ? {
        fd_code: j.data.fd_code, fd_name: j.data.fd_name, fd_full_name: j.data.fd_full_name,
        fd_status: j.data.fd_status, fund_status: j.data.fund_status, sale_status: j.data.sale_status,
        ipo_start: j.data.ipo_start_date ? new Date(j.data.ipo_start_date).toISOString().slice(0,10) : null,
        keeper: j.data.keeper_name, unit_nav: j.data.fund_derived && j.data.fund_derived.unit_nav,
        derived_end: j.data.fund_derived && j.data.fund_derived.end_date,
      } : { result_code: j.result_code, message: j.message };
    } catch (e) { o[role + '_info'] = { err: String(e.message) }; }
  }
  // em
  for (const role of ['be','fr']) {
    const code = role === 'be' ? p.be : p.fr;
    let t = '';
    try { t = fs.readFileSync(path.join(RAW, role + '_' + code + '_em.txt'), 'utf8'); } catch(e) {}
    const is404 = /页面未找到/.test(t);
    const nm = t.match(/var fS_name\s*=\s*"([^"]*)"/);
    const tr = t.match(/var Data_netWorthTrend\s*=\s*(\[[\s\S]*?\]);/);
    let len = null, first = null, last = null;
    if (tr) { try { const a = JSON.parse(tr[1]); len = a.length; if (len) { first = new Date(a[0].x).toISOString().slice(0,10); last = new Date(a[len-1].x).toISOString().slice(0,10); } } catch(e) {} }
    o[role + '_em'] = { http: '200', is404, fS_name: nm ? nm[1] : null, trend_len: len, first, last, bytes: t.length };
  }
  out.push(o);
}
fs.writeFileSync(path.join(__dirname, '_analysis.json'), JSON.stringify(out, null, 1), 'utf8');
console.log(JSON.stringify(out, null, 1));
