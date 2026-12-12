import sqlite3, json
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
def q(s, p=()):
    return [dict(r) for r in c.execute(s, p)]
def cs(s, p=()):
    return {str(r[0]) for r in c.execute(s, p)}
S314 = set('006922,027265,027266,027928,027929,027961,027962,028274,028275,028323,028324,028987,028988,029162,029163,029184,029185,029417,029418,029492,029493,029551,029552,029559,029560,029618,029619,029640,029641,029664,029665,029673,029674,029745,029746,029823,029824,029860,029861,029864,029865,029872,029873,029876,029877,029941,029942,029943,029972,029973,030029,030030,030069,030070,030071,030072,030075,030076,030078,030097,030099,030101,030105,030112,030114,030125,030131,030143,030144,030145,030163,030166,030170,030177,030187,030188,030210,030212,030217,030221,030226,030227,030228,030230,030233,030237,030238,030240,030244,030250,030270,030279,030286,030287,030293,030340,030349,030360,030369,030378,030379,030400,030404,030407,030440,030483,030511,030517,030527,030536,030572,030576,030584,030589,030618,030655,030662,030667,030672,030677,030860,030882,030889,030890,030892,030894,030895,030896,030897,030916,030917,030919,030921,030971,030973,030975,030977,030996,030998,031004,031010,031015,031029,031032,031035,031040,031048,031053,031054,031062,031068,031106,031107,031114,031115,031126,031128,031156,031158,031168,031180,031182,031213,031215,031226,031234,031238,031268,031272,031273,031275,031279,031283,031288,031291,031292,031294,031299,031305,031307,031310,031314,031324,031326,031328,031355,031359,031373,031379,031380,031384,031387,031391,031399,031402,031405,031407,031415,031417,031423,031436,031449,031476,031486,031494,031498,031512,031518,031541,031545,031558,031563,031569,031574,031577,031608,031616,031617,031619,031633,031638,031645,031661,031675,031697,031701,031705,031715,031730,031745,031748,031754,031759,031760,031770,031780,031789,031794,031797,031800,031816,031819,031820,031846,031848,031851,031854,031855,031858,031859,031873,031887,031889,031895,031911,031914,031928,031940,031951,031952,031972,031974,031977,031980,031990,031992,031993,032012,032014,032015,032019,032030,032042,032043,032110,032132,032168,032178,032191,032198,032201,032203,032210,032211,032212,032220,032224,032227,032228,032234,032241,032242,032244,032251,032281,032282,032321,032325,032326,032347,032354,032355,032373,032374,032376,032387,032402,032417,032418,032429,032430,032437,032444,960034'.split(','))
out = {}
out['dir_cols'] = [r['name'] for r in q('PRAGMA table_info(src_directory)')]
dir_bds = [r['d'] for r in q('SELECT DISTINCT business_date d FROM src_directory ORDER BY d DESC LIMIT 8')]
out['dir_dates'] = dir_bds
out['dir_presence_314'] = {}
for bd in dir_bds[:6]:
    s = cs('SELECT code FROM src_directory WHERE business_date=?', (bd,))
    out['dir_presence_314'][bd] = len(S314 & s)
out['jbgk_any_314'] = len(S314 & cs('SELECT DISTINCT code FROM src_jbgk_profile'))
jmax = q('SELECT MAX(business_date) d FROM src_jbgk_profile')[0]['d']
out['jbgk_max'] = jmax
out['jbgk_at_max_314'] = len(S314 & cs('SELECT code FROM src_jbgk_profile WHERE business_date=?', (jmax,)))
out['jbgk_estab_any_314'] = len(S314 & cs("SELECT DISTINCT code FROM src_jbgk_profile WHERE estab_date IS NOT NULL AND estab_date<>''"))
out['fund_first_seen_314'] = q('SELECT first_seen_date, COUNT(*) n FROM fund WHERE fcode IN (' + ','.join('?'*len(S314)) + ') GROUP BY 1 ORDER BY n DESC', tuple(sorted(S314)))
out['estab_future_fls'] = q("SELECT l.fcode, f.name, f.type_text, f.fund_status, l.lifecycle_state, l.availability_state, l.estab_date fls_estab, f.estab_date fund_estab, f.first_seen_date, (SELECT COUNT(*) FROM fund_nav_daily n WHERE n.fcode=f.fcode) nav_rows, (SELECT MAX(nav_date) FROM fund_nav_daily n WHERE n.fcode=f.fcode) last_nav, (SELECT estab_date FROM src_jbgk_profile p WHERE p.code=f.fcode ORDER BY business_date DESC LIMIT 1) jbgk_estab, (SELECT business_date FROM src_jbgk_profile p WHERE p.code=f.fcode ORDER BY business_date DESC LIMIT 1) jbgk_bd, f.company_name FROM fund_lifecycle_state l JOIN fund f ON f.fcode=l.fcode WHERE l.estab_date > '2026-12-12' ORDER BY l.estab_date, l.fcode")
out['estab_future_fund'] = q("SELECT fcode, estab_date, name FROM fund WHERE estab_date > '2026-12-12' ORDER BY estab_date, fcode")
out['estab_future_by_date'] = q("SELECT estab_date, COUNT(*) n FROM fund_lifecycle_state WHERE estab_date > '2026-12-12' GROUP BY 1 ORDER BY 1")
out['estab_eq_20270107'] = q("SELECT COUNT(*) n FROM fund_lifecycle_state WHERE estab_date='2027-01-07'")[0]['n']
out['nav_before_estab'] = q("SELECT COUNT(*) n FROM fund f WHERE f.estab_date > '2026-12-12' AND EXISTS (SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode AND d.nav_date < f.estab_date)")[0]['n']
out['nav_before_estab_fls'] = q("SELECT COUNT(*) n FROM fund_lifecycle_state l WHERE l.estab_date > '2026-12-12' AND EXISTS (SELECT 1 FROM fund_nav_daily d WHERE d.fcode=l.fcode AND d.nav_date < l.estab_date)")[0]['n']
print(json.dumps(out, ensure_ascii=False, default=str))