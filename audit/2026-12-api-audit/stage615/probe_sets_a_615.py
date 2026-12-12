import sqlite3, json, sys
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
def q(s, p=()):
    return [dict(r) for r in c.execute(s, p)]
def cs(s, p=()):
    return {str(r[0]) for r in c.execute(s, p)}
C314 = '006922,027265,027266,027928,027929,027961,027962,028274,028275,028323,028324,028987,028988,029162,029163,029184,029185,029417,029418,029492,029493,029551,029552,029559,029560,029618,029619,029640,029641,029664,029665,029673,029674,029745,029746,029823,029824,029860,029861,029864,029865,029872,029873,029876,029877,029941,029942,029943,029972,029973,030029,030030,030069,030070,030071,030072,030075,030076,030078,030097,030099,030101,030105,030112,030114,030125,030131,030143,030144,030145,030163,030166,030170,030177,030187,030188,030210,030212,030217,030221,030226,030227,030228,030230,030233,030237,030238,030240,030244,030250,030270,030279,030286,030287,030293,030340,030349,030360,030369,030378,030379,030400,030404,030407,030440,030483,030511,030517,030527,030536,030572,030576,030584,030589,030618,030655,030662,030667,030672,030677,030860,030882,030889,030890,030892,030894,030895,030896,030897,030916,030917,030919,030921,030971,030973,030975,030977,030996,030998,031004,031010,031015,031029,031032,031035,031040,031048,031053,031054,031062,031068,031106,031107,031114,031115,031126,031128,031156,031158,031168,031180,031182,031213,031215,031226,031234,031238,031268,031272,031273,031275,031279,031283,031288,031291,031292,031294,031299,031305,031307,031310,031314,031324,031326,031328,031355,031359,031373,031379,031380,031384,031387,031391,031399,031402,031405,031407,031415,031417,031423,031436,031449,031476,031486,031494,031498,031512,031518,031541,031545,031558,031563,031569,031574,031577,031608,031616,031617,031619,031633,031638,031645,031661,031675,031697,031701,031705,031715,031730,031745,031748,031754,031759,031760,031770,031780,031789,031794,031797,031800,031816,031819,031820,031846,031848,031851,031854,031855,031858,031859,031873,031887,031889,031895,031911,031914,031928,031940,031951,031952,031972,031974,031977,031980,031990,031992,031993,032012,032014,032015,032019,032030,032042,032043,032110,032132,032168,032178,032191,032198,032201,032203,032210,032211,032212,032220,032224,032227,032228,032234,032241,032242,032244,032251,032281,032282,032321,032325,032326,032347,032354,032355,032373,032374,032376,032387,032402,032417,032418,032429,032430,032437,032444,960034'
S314 = set(x for x in C314.split(',') if x)
sys.path.insert(0, '/opt/src')
from fundana import collect as cm
bond = set(cm.select_codes(conn, 'bond'))
S285 = S314 & bond
S29 = S314 - bond
S221 = cs("SELECT f.fcode FROM fund f WHERE f.first_seen_date='2026-12-08' AND NOT EXISTS(SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode)")
late3 = {'031942','031975','032010'}
S224 = S221 | late3
S72 = cs("SELECT fcode FROM fund_lifecycle_state WHERE availability_state='NOT_CHECKED'")
S230 = cs("SELECT fcode FROM fund_lifecycle_state WHERE availability_state='NO_VENDOR_NAV_SERIES'")
S24 = cs("SELECT fcode FROM fund_lifecycle_state WHERE lifecycle_state='NOT_EFFECTIVE'")
S238all = cs("SELECT fcode FROM fund_lifecycle_state WHERE estab_date IS NOT NULL AND estab_date<>''")
S238 = S238all & S285
S47 = S285 - S238all
S_no_nav = cs('SELECT f.fcode FROM fund f WHERE NOT EXISTS(SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode)')
out = {}
out['counts'] = {'S314':len(S314),'S285':len(S285),'S29':len(S29),'S221':len(S221),'S224':len(S224),'S238_285':len(S238),'S47_285':len(S47),'S238_all':len(S238all),'S72':len(S72),'S230':len(S230),'S24':len(S24),'no_nav_all':len(S_no_nav)}
out['S314_minus_union'] = {'union_72_230_24': len(S72|S230|S24), 'inter_314_union': len(S314 & (S72|S230|S24)), 'S314_not_in_union': len(S314 - (S72|S230|S24))}
out['S314_not_in_union_codes'] = sorted(S314 - (S72|S230|S24))
out['state_of_314'] = q("SELECT l.lifecycle_state, l.disclosure_state, l.availability_state, COUNT(*) n FROM fund_lifecycle_state l WHERE l.fcode IN (" + ','.join('?'*len(S314)) + ") GROUP BY 1,2,3 ORDER BY n DESC", tuple(sorted(S314)))
out['state_of_285'] = q("SELECT l.lifecycle_state, l.disclosure_state, l.availability_state, COUNT(*) n FROM fund_lifecycle_state l WHERE l.fcode IN (" + ','.join('?'*len(S285)) + ") GROUP BY 1,2,3 ORDER BY n DESC", tuple(sorted(S285)))
out['state_of_29'] = q("SELECT l.lifecycle_state, l.disclosure_state, l.availability_state, COUNT(*) n FROM fund_lifecycle_state l WHERE l.fcode IN (" + ','.join('?'*len(S29)) + ") GROUP BY 1,2,3 ORDER BY n DESC", tuple(sorted(S29)))
out['S29_detail'] = q("SELECT f.fcode, f.name, f.type_text, f.type_group, f.fund_status, f.estab_date, f.first_seen_date, (SELECT COUNT(*) FROM fund_nav_daily n WHERE n.fcode=f.fcode) nav_rows, (SELECT type_text FROM src_directory d WHERE d.code=f.fcode AND d.business_date=(SELECT MAX(business_date) FROM src_directory)) dir_type, l.lifecycle_state, l.availability_state, l.estab_date fls_estab FROM fund f LEFT JOIN fund_lifecycle_state l ON l.fcode=f.fcode WHERE f.fcode IN (" + ','.join('?'*len(S29)) + ") ORDER BY f.fcode", tuple(sorted(S29)))
names = ['S314','S285','S29','S221','S224','S238','S47','S72','S230','S24','S_no_nav']
sets = dict(S314=S314,S285=S285,S29=S29,S221=S221,S224=S224,S238=S238,S47=S47,S72=S72,S230=S230,S24=S24,S_no_nav=S_no_nav)
mat = {}
for a in names:
    for b in names:
        if a < b:
            i = len(sets[a] & sets[b]); u = len(sets[a] | sets[b])
            mat[a+'&'+b] = {'inter': i, 'union': u, 'jaccard': round(i/u, 4) if u else None}
out['pairwise'] = mat
out['estab_gap'] = q("SELECT SUM(CASE WHEN f.estab_date IS NOT NULL AND f.estab_date<>'' THEN 1 ELSE 0 END) fund_estab_nonnull, SUM(CASE WHEN l.estab_date IS NOT NULL AND l.estab_date<>'' THEN 1 ELSE 0 END) fls_estab_nonnull, SUM(CASE WHEN (f.estab_date IS NULL OR f.estab_date='') AND l.estab_date IS NOT NULL AND l.estab_date<>'' THEN 1 ELSE 0 END) fls_only FROM fund f JOIN fund_lifecycle_state l ON l.fcode=f.fcode")
out['estab_gap_314'] = q("SELECT SUM(CASE WHEN f.estab_date IS NOT NULL AND f.estab_date<>'' THEN 1 ELSE 0 END) fund_estab_nonnull, SUM(CASE WHEN l.estab_date IS NOT NULL AND l.estab_date<>'' THEN 1 ELSE 0 END) fls_estab_nonnull, SUM(CASE WHEN (f.estab_date IS NULL OR f.estab_date='') AND l.estab_date IS NOT NULL AND l.estab_date<>'' THEN 1 ELSE 0 END) fls_only FROM fund f JOIN fund_lifecycle_state l ON l.fcode=f.fcode WHERE f.fcode IN (" + ','.join('?'*len(S314)) + ")", tuple(sorted(S314)))
out['estab_gap_230'] = q("SELECT SUM(CASE WHEN f.estab_date IS NOT NULL AND f.estab_date<>'' THEN 1 ELSE 0 END) fund_estab_nonnull, SUM(CASE WHEN l.estab_date IS NOT NULL AND l.estab_date<>'' THEN 1 ELSE 0 END) fls_estab_nonnull, SUM(CASE WHEN (f.estab_date IS NULL OR f.estab_date='') AND l.estab_date IS NOT NULL AND l.estab_date<>'' THEN 1 ELSE 0 END) fls_only FROM fund f JOIN fund_lifecycle_state l ON l.fcode=f.fcode WHERE f.fcode IN (" + ','.join('?'*len(S230)) + ")", tuple(sorted(S230)))
print(json.dumps(out, ensure_ascii=False, default=str))