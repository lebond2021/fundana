
const fs = require('fs');
const path = require('path');
const OUT = path.join(__dirname, '_raw');
fs.mkdirSync(OUT, { recursive: true });

const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36';
const log = [];
let n = 0;

async function get(url, tag, extraHeaders) {
  n++;
  const t0 = Date.now();
  const rec = { n, tag, url, status: null, bytes: 0, ms: 0, err: null };
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 30000);
    const res = await fetch(url, {
      headers: { 'User-Agent': UA, 'Accept': '*/*', 'Referer': 'https://danjuanapp.com/', ...(extraHeaders || {}) },
      signal: ctrl.signal,
    });
    clearTimeout(timer);
    const body = await res.text();
    rec.status = res.status;
    rec.bytes = body.length;
    rec.ms = Date.now() - t0;
    const file = path.join(OUT, tag + '.txt');
    fs.writeFileSync(file, body, 'utf8');
    rec.file = path.basename(file);
  } catch (e) {
    rec.err = String(e && e.message || e);
    rec.ms = Date.now() - t0;
  }
  log.push(rec);
  return rec;
}

const pairs = [
  { be: '213907', fr: '213007', name: '宝盈增强收益债券A/B(后端)' },
  { be: '000108', fr: '000107', name: '富国稳健增强债券A/B(后端)' },
  { be: '001002', fr: '001001', name: '华夏债券A/B(后端)' },
  { be: '051011', fr: '050011', name: '博时信用债券A/B(后端)' },
  { be: '041009', fr: '040009', name: '华安稳定收益债券A(后端)' },
];

(async () => {
  for (const p of pairs) {
    for (const [role, code] of [['be', p.be], ['fr', p.fr]]) {
      await get('https://danjuanapp.com/djapi/fund/' + code, role + '_' + code + '_info');
      for (const page of [1, 2, 3]) {
        await get('https://danjuanapp.com/djapi/fund/nav/history/' + code + '?page=' + page + '&size=1000', role + '_' + code + '_nav_p' + page);
        await new Promise(r => setTimeout(r, 250));
      }
      await get('https://fund.eastmoney.com/pingzhongdata/' + code + '.js', role + '_' + code + '_em', { Referer: 'https://fund.eastmoney.com/' });
      await new Promise(r => setTimeout(r, 250));
    }
  }
  fs.writeFileSync(path.join(__dirname, '_requests.json'), JSON.stringify(log, null, 1), 'utf8');
  const ok = log.filter(x => x.status === 200).length;
  console.log('TOTAL_REQUESTS=' + log.length + ' OK200=' + ok);
  for (const r of log) console.log([r.n, r.tag, r.status, r.bytes, r.ms + 'ms', r.err || ''].join(' '));
})();
