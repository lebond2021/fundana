import sqlite3, json, sys
from pathlib import Path
sys.path.insert(0, '/opt/src')
import fundana.config as cfgmod
cfgmod.ROOT = Path('/app')
from fundana import universe, navcadence, coverage_policy
cfg = cfgmod.load_config()
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
def cs(s,p=()):
    return {str(r[0]) for r in c.execute(s,p)}
S314 = set('006922,027265,027266,027928,027929,027961,027962,028274,028275,028323,028324,028987,028988,029162,029163,029184,029185,029417,029418,029492,029493,029551,029552,029559,029560,029618,029619,029640,029641,029664,029665,029673,029674,029745,029746,029823,029824,029860,029861,029864,029865,029872,029873,029876,029877,029941,029942,029943,029972,029973,030029,030030,030069,030070,030071,030072,030075,030076,030078,030097,030099,030101,030105,030112,030114,030125,030131,030143,030144,030145,030163,030166,030170,030177,030187,030188,030210,030212,030217,030221,030226,030227,030228,030230,030233,030237,030238,030240,030244,030250,030270,030279,030286,030287,030293,030340,030349,030360,030369,030378,030379,030400,030404,030407,030440,030483,030511,030517,030527,030536,030572,030576,030584,030589,030618,030655,030662,030667,030672,030677,030860,030882,030889,030890,030892,030894,030895,030896,030897,030916,030917,030919,030921,030971,030973,030975,030977,030996,030998,031004,031010,031015,031029,031032,031035,031040,031048,031053,031054,031062,031068,031106,031107,031114,031115,031126,031128,031156,031158,031168,031180,031182,031213,031215,031226,031234,031238,031268,031272,031273,031275,031279,031283,031288,031291,031292,031294,031299,031305,031307,031310,031314,031324,031326,031328,031355,031359,031373,031379,031380,031384,031387,031391,031399,031402,031405,031407,031415,031417,031423,031436,031449,031476,031486,031494,031498,031512,031518,031541,031545,031558,031563,031569,031574,031577,031608,031616,031617,031619,031633,031638,031645,031661,031675,031697,031701,031705,031715,031730,031745,031748,031754,031759,031760,031770,031780,031789,031794,031797,031800,031816,031819,031820,031846,031848,031851,031854,031855,031858,031859,031873,031887,031889,031895,031911,031914,031928,031940,031951,031952,031972,031974,031977,031980,031990,031992,031993,032012,032014,032015,032019,032030,032042,032043,032110,032132,032168,032178,032191,032198,032201,032203,032210,032211,032212,032220,032224,032227,032228,032234,032241,032242,032244,032251,032281,032282,032321,032325,032326,032347,032354,032355,032373,032374,032376,032387,032402,032417,032418,032429,032430,032437,032444,960034'.split(','))
S238 = cs("SELECT fcode FROM fund_lifecycle_state WHERE estab_date IS NOT NULL AND estab_date<>''") & S314
S230 = cs("SELECT fcode FROM fund_lifecycle_state WHERE lifecycle_state='UNKNOWN' AND availability_state='NO_VENDOR_NAV_SERIES'")
S29 = S314 - cs('SELECT code FROM src_jbgk_profile WHERE business_date=?', ('2026-12-11',))
S72 = cs("SELECT fcode FROM fund_lifecycle_state WHERE lifecycle_state='UNKNOWN' AND availability_state='NOT_CHECKED'")
S24 = cs("SELECT fcode FROM fund_lifecycle_state WHERE lifecycle_state='NOT_EFFECTIVE'")
S285 = S314 - S29
dates = ['2026-12-10','2026-12-11','2026-12-31','2027-01-01','2027-01-06','2027-01-07','2027-01-08','2027-03-01']
tbl = {}; prev = None
for d in dates:
    pools = universe.build_pools(conn, cfg, d, None)
    members = pools['members']; codes = [str(m['fcode']) for m in members]
    meta = navcadence.load_meta(conn, codes)
    h = navcadence.load_histories(conn, codes, d, 180)
    ev = coverage_policy._evidence_map(conn, d)
    rows = [coverage_policy.build_row(m, meta.get(str(m['fcode'])) or {}, h.get(str(m['fcode']), []), d, ev) for m in members]
    s = coverage_policy.summarize(rows, d, d)
    due = {r['fcode'] for r in rows if r['due']}
    gained = sorted(due - prev) if prev is not None else []
    fs = {}
    for code in gained:
        k = str((meta.get(code) or {}).get('first_seen_date') or 'NULL'); fs[k] = fs.get(k,0)+1
    tbl[d] = {'pool': s['full_universe_size'], 'due': s['due_universe_size'], 'due_cov': s['verified_due_covered'], 'due_pct': round(100.0*s['verified_due_covered']/max(1,s['due_universe_size']),2), 'full_pct': round(100.0*s['exact_date_coverage']['pct'],2), 'unknown_sched': s['unknown_schedule_count'], 'gained': len(gained), 'gained_fs': fs, 'lost': len(prev-due) if prev is not None else 0, 'S314_due': len(due & S314), 'S238_due': len(due & S238), 'S230_due': len(due & S230), 'S72_due': len(due & S72), 'S24_due': len(due & S24), 'S29_due': len(due & S29), 'blocked': s['blocked_by']}
    prev = due
out = {'sizes': {'S314': len(S314), 'S285': len(S285), 'S29': len(S29), 'S238': len(S238), 'S72': len(S72), 'S230': len(S230), 'S24': len(S24)}, 'table': tbl}
names = {'S314': S314, 'S285': S285, 'S29': S29, 'S238': S238, 'S72': S72, 'S230': S230, 'S24': S24}
mat = {}
ks = list(names)
for i in range(len(ks)):
    for j in range(i+1, len(ks)):
        mat[ks[i]+'&'+ks[j]] = len(names[ks[i]] & names[ks[j]])
out['matrix'] = mat
out['S238_not_S314'] = len(S238 - S314)
out['S230_intersect_S314'] = len(S230 & S314)
print(json.dumps(out, ensure_ascii=False, default=str))