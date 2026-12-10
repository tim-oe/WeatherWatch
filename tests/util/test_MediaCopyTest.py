import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from util.MediaCopy import MediaCopy
from util.NasTarget import NasTarget


class MediaCopyTest(unittest.TestCase):

    def setUp(self):
        NasTarget.inst = None
        NasTarget.inited = False

    def tearDown(self):
        NasTarget.inst = None
        NasTarget.inited = False

    def _image(self) -> Path:
        root = Path(tempfile.mkdtemp(prefix="ww-copy-"))
        self.addCleanup(shutil.rmtree, root, True)
        image = root / "2026-12-09-14-07-24.jpg"
        image.write_text("still", encoding="utf-8")
        return image

    def test_successful_copy_removes_the_still(self):
        image = self._image()
        with patch.object(NasTarget, "ensure_ready", return_value=True), patch.object(NasTarget, "send", return_value=True) as send:
            MediaCopy().publish_still(image)
        send.assert_called_once()
        self.assertEqual(send.call_args.args[1], "pix/2026")
        self.assertFalse(image.exists())

    def test_failed_copy_keeps_the_still(self):
        image = self._image()
        with patch.object(NasTarget, "ensure_ready", return_value=True), patch.object(NasTarget, "send", return_value=False):
            MediaCopy().publish_still(image)
        self.assertTrue(image.is_file())

    def test_undated_name_is_kept(self):
        image = self._image().with_name("notes.txt")
        image.write_text("note", encoding="utf-8")
        with patch.object(NasTarget, "ensure_ready", return_value=True), patch.object(NasTarget, "send") as send:
            MediaCopy().publish_still(image)
        send.assert_not_called()
        self.assertTrue(image.is_file())

    def test_offline_share_keeps_the_still(self):
        image = self._image()
        with patch.object(NasTarget, "ensure_ready", return_value=False), patch.object(NasTarget, "send") as send:
            MediaCopy().publish_still(image)
        send.assert_not_called()
        self.assertTrue(image.is_file())
