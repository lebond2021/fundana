"""容器入口契约：一次性命令不得被静默替换成 serve。

2026-12-10：docker run ... image python -m fundana backup ... 实际执行了
entrypoint 的 serve，并在启动时把 0056-0058 迁移应用到生产库。一次性容器
本应 --entrypoint python，但入口本身也不该在收到参数时忽略它们。
"""
import pathlib
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "deploy" / "docker" / "entrypoint.sh"


class EntrypointTest(unittest.TestCase):
    def test_explicit_command_is_executed(self):
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('if [ "$#" -gt 0 ]; then', text)
        self.assertIn('exec "$@"', text)
        # 默认路径必须仍然是 serve（未给命令时）
        self.assertIn("exec python -m fundana serve", text)
        # 参数透传必须排在 serve 之前
        self.assertLess(text.index('exec "$@"'), text.index("exec python -m fundana serve"))


if __name__ == "__main__":
    unittest.main()
