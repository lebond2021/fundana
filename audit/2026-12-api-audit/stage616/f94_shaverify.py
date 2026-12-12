import gzip, hashlib, json, sqlite3
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
rows = conn.execute("SELECT sha256, bytes_gz FROM raw_object").fetchall()
shas = set("""03e5c6ec2dd6adec4e741e4da5bce20928caf8f83f9bd9c933c5ea781b8a8a78
04f8f6d09b2c8be3ec582e3bb237f0bfb7ceb4816b5a8b33046d855f14c25feb
12a470ba5f3144ec6f56e4efcb97e8e0575a631f5bef8383a2a41c54e4a4abb8
317c40fae712b924f2652d31bc73daffc5a1778212eb4b3e05ae0b1bcb9e7586
534cf754cdde511771120e215c0684664426370180da45b6c1cdac76355b8a6f
570fd41ba5673f4bf97a2b7321b39581472ef57b1e9b89f99c9d3f7ff27a48f6
6eabf210e5f46fe7071471b028b714194e0f2dd779be664630c9390b240e10d5
760aea3d5c36e956d6eb9f9f427958c5a8c11b8e6cf9ba82d2e3c57a95cfebf6
84048469cf1c383a534a9dfb9f711d7b7d6019fe4696be0ec18f8fc8b26c8912
97f0c1ace03295184e6fae49d7ba1d00be047af2c3fad7d9153bceeb19ee8b4b
b3d1b958e1cd319c1048734d6764a7ed4cc67397aa2c47f4c633dc7ad77ed9f1
c8519e24e145b21cb8fd95f7e149519136adb94ac0403173f57f2f514a9bc8ff
d6dea579d778043836433f02daa2bab5a0cd43632ed3c0a5a3b14f339be4c6d3
ddd7ce931e534cafeaa6a9cb794250b47eadf31b1a3928c554300611ff6f5f87
e7fc13cb77b42208ff62b3814a37c2ceef55301b14f92e69e416dddfd2d5d2f5
f35559a76f73475382662add67f225b12b985ca04033d9e62793e61b3b02d7de
fdee2450cfe2408f607815b0c0980aa768c7a18a9a3a8a97a4fd77fb72e99f05""".split())
out = []
for sha, blob in rows:
    if sha not in shas: continue
    data = gzip.decompress(blob)
    out.append({"sha256": sha, "gz_bytes": len(blob), "raw_bytes": len(data),
                "sha256_raw_matches": hashlib.sha256(data).hexdigest() == sha,
                "sha256_gz": hashlib.sha256(blob).hexdigest()[:16]})
print(json.dumps({"n": len(out), "rows": out}, ensure_ascii=False))