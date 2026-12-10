"""发布指针契约：符号链接与文本指针两种形态，读端语义一致，逃逸一律拒绝。"""
import tempfile
import unittest
from pathlib import Path

from fundana.publish import pointer


class TestPointer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "reports"
        self.rev1 = self.root / "runs/run1/revisions/rev1"
        self.rev1.mkdir(parents=True)
        (self.rev1 / "summary.md").write_text("rev1", encoding="utf-8")
        self.name = ".publication_current"

    def tearDown(self):
        self.tmp.cleanup()

    def test_write_then_read_roundtrip(self):
        kind = pointer.write(self.root, self.name, "runs/run1/revisions/rev1")
        self.assertIn(kind, ("symlink", "file"))
        self.assertEqual(pointer.kind(self.root, self.name), kind)
        self.assertEqual(pointer.read(self.root, self.name), self.rev1.resolve())

    def test_second_write_replaces_previous(self):
        pointer.write(self.root, self.name, "runs/run1/revisions/rev1")
        rev2 = self.root / "runs/run1/revisions/rev2"
        rev2.mkdir(parents=True)
        pointer.write(self.root, self.name, "runs/run1/revisions/rev2")
        self.assertEqual(pointer.read(self.root, self.name), rev2.resolve())

    def test_text_pointer_is_relative_single_line(self):
        kind = pointer.write(self.root, self.name, "runs/run1/revisions/rev1")
        if kind != "file":
            self.skipTest("本机支持符号链接，文本指针路径未启用")
        raw = (self.root / self.name).read_text(encoding="utf-8")
        self.assertEqual(raw.strip(), "runs/run1/revisions/rev1")
        self.assertEqual(raw.count(chr(10)), 1)

    def test_missing_pointer_raises(self):
        with self.assertRaises(pointer.PointerError):
            pointer.read(self.root, self.name)

    def test_empty_pointer_raises(self):
        (self.root / self.name).write_text("", encoding="utf-8")
        with self.assertRaises(pointer.PointerError):
            pointer.read(self.root, self.name)

    def test_escape_rejected(self):
        (self.root / self.name).write_text("../outside" + chr(10), encoding="utf-8")
        with self.assertRaises(pointer.PointerError):
            pointer.read(self.root, self.name)

    def test_absolute_target_rejected(self):
        (self.root / self.name).write_text(str(self.rev1) + chr(10), encoding="utf-8")
        with self.assertRaises(pointer.PointerError):
            pointer.read(self.root, self.name)

    def test_missing_revision_dir_raises(self):
        pointer.write(self.root, self.name, "runs/run1/revisions/nope")
        with self.assertRaises(pointer.PointerError):
            pointer.read(self.root, self.name)

    def test_real_directory_is_not_overwritten(self):
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / self.name).mkdir()
        with self.assertRaises(pointer.PointerError):
            pointer.write(self.root, self.name, "runs/run1/revisions/rev1")


if __name__ == "__main__":
    unittest.main()
