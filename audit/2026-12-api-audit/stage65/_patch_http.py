import io, re, pathlib
p = pathlib.Path("fundana/fetch/http.py")
src = p.read_text(encoding="utf-8")
start = src.index("    def get(self, source_id")
end = src.index("    def post_form(")
seg = src[start:end]
seg2 = seg.replace(
    "        spec = self.cfg.sources[source_id]\n        url = self.build_url(source_id, key, variables)",
    "        spec = self.cfg.sources[source_id]\n        url = self.build_url(source_id, key, variables)\n"
    "        # 缓存/状态键必须带变量：分页与参数化资源共用同一个 key 时，\n"
    "        # 第二次请求会命中第一次的缓存（DJ-03 实测 page=2 拿到 page=1 的 5 条）。\n"
    "        skey = self._state_key(key, variables, params)",
    1)
seg2 = seg2.replace("self.is_fresh(source_id, key)", "self.is_fresh(source_id, skey)")
seg2 = seg2.replace("source_id, key, url, started_at", "source_id, skey, url, started_at")
seg2 = seg2.replace('source_id, key or "-",', 'source_id, skey or "-",')
assert "skey = self._state_key" in seg2
assert seg2.count("skey") >= 8, seg2.count("skey")
src2 = src[:start] + seg2 + src[end:]
helper = '''    @staticmethod
    def _state_key(key: str | None, variables: dict[str, Any] | None,
                   params: dict[str, Any] | None) -> str | None:
        """缓存键 = 资源键 + 全部请求变量/查询参数（顺序无关）。"""
        parts = []
        for name, val in sorted((variables or {}).items()):
            parts.append("%s=%s" % (name, val))
        for name, val in sorted((params or {}).items()):
            parts.append("%s=%s" % (name, val))
        if not parts:
            return key
        return "%s|%s" % (key or "-", "&".join(parts))

    def get(self, source_id: str'''
src2 = src2.replace("    def get(self, source_id: str", helper, 1)
p.write_text(src2, encoding="utf-8")
print("patched", src2.count("_state_key"))
