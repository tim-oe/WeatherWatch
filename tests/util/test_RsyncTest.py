import tempfile
import unittest
from pathlib import Path

from util.Rsync import Rsync


class RsyncTest(unittest.TestCase):

    def test_archive_nonzero_returns_false(self):
        rsync = Rsync()
        rsync.BASE_CMD = ["python3", "-c", "import sys; sys.exit(3)"]
        self.assertFalse(rsync.archive("src", "dest"))

    def test_archive_timeout_returns_false(self):
        rsync = Rsync()
        rsync.BASE_CMD = ["python3", "-c", "import time; time.sleep(30)"]
        rsync.ARCHIVE_TIMEOUT = 0.2
        self.assertFalse(rsync.archive("src", "dest"))

    def test_archive_success_returns_true(self):
        rsync = Rsync()
        rsync.BASE_CMD = ["python3", "-c", "import sys; sys.exit(0)"]
        self.assertTrue(rsync.archive("src", "dest"))

    def test_copy_names_copies_only_the_listed_file(self):
        rsync = Rsync()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "src"
            dest = root / "dest"
            source.mkdir()
            dest.mkdir()
            (source / "2024-10-20-06-43-02.jpg").write_text("kept", encoding="utf-8")
            (source / "other.jpg").write_text("left", encoding="utf-8")
            self.assertTrue(rsync.copy_names(source, ["2024-10-20-06-43-02.jpg"], dest, 30))
            self.assertEqual((dest / "2024-10-20-06-43-02.jpg").read_text(encoding="utf-8"), "kept")
            self.assertFalse((dest / "other.jpg").exists())

    def test_copy_filtered_uses_the_name_prefix(self):
        rsync = Rsync()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "src"
            dest = root / "dest"
            source.mkdir()
            dest.mkdir()
            (source / "2024-10-20-06-43-02.jpg").write_text("day", encoding="utf-8")
            (source / "2024-10-21-06-43-02.jpg").write_text("next", encoding="utf-8")
            self.assertTrue(rsync.copy_filtered(source, dest, "2024-10-20", 30))
            self.assertTrue((dest / "2024-10-20-06-43-02.jpg").is_file())
            self.assertFalse((dest / "2024-10-21-06-43-02.jpg").exists())
