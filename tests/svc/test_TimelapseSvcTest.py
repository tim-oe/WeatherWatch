import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path
from subprocess import TimeoutExpired
from unittest.mock import MagicMock, patch

from svc.TimelapseSvc import TimelapseSvc
from util.NasTarget import NasTarget


class TimelapseSvcTest(unittest.TestCase):
    def setUp(self):
        TimelapseSvc.inst = None
        TimelapseSvc.inited = False
        NasTarget.inst = None
        NasTarget.inited = False

    def tearDown(self):
        TimelapseSvc.inst = None
        TimelapseSvc.inited = False
        NasTarget.inst = None
        NasTarget.inited = False

    def test(self):
        svc: TimelapseSvc = TimelapseSvc()
        try:
            svc.process()
        finally:
            svc._pending_path().unlink(missing_ok=True)

    def test_process_timeout_kills_process(self):
        """When p.wait() raises TimeoutExpired, p.kill() must be called."""
        svc = TimelapseSvc()
        mock_proc = MagicMock()
        mock_proc.__enter__ = lambda s: mock_proc
        mock_proc.__exit__ = MagicMock(return_value=False)
        mock_proc.wait.side_effect = TimeoutExpired(cmd="test", timeout=60)

        with tempfile.TemporaryDirectory() as tmp, patch.object(
            svc, "_days", return_value=[date(2024, 10, 20)]
        ), patch.object(svc, "_assemble", return_value=Path(tmp)), patch.object(
            svc, "_retry_videos"
        ), patch("svc.TimelapseSvc.Popen", return_value=mock_proc):
            svc.process()

        mock_proc.kill.assert_called_once()

    def test_build_removes_local_files_only_after_copy(self):
        svc = TimelapseSvc()
        root = Path(tempfile.mkdtemp(prefix="ww-lapse-"))
        self.addCleanup(shutil.rmtree, root, True)
        pix = root / "pix"
        vid = root / "vid"
        pix.mkdir()
        vid.mkdir()
        image = pix / "2024-10-20-06-43-02.jpg"
        image.write_text("still", encoding="utf-8")
        svc._camera_folder = pix
        svc._extension = ".jpg"
        svc._timelapse_folder = vid
        svc._video_ext = ".mp4"
        day = date(2024, 10, 20)

        def encode(_day, _images):
            (vid / "2024-10-20.mp4").write_text("video", encoding="utf-8")
            return True

        with patch.object(NasTarget, "pull_prefix", return_value=False), patch.object(
            svc, "_encode", side_effect=encode
        ), patch.object(NasTarget, "send", return_value=True):
            svc._build(day)
        self.assertFalse(image.exists())
        self.assertFalse((vid / "2024-10-20.mp4").exists())

    def test_build_keeps_local_files_when_the_copy_fails(self):
        svc = TimelapseSvc()
        root = Path(tempfile.mkdtemp(prefix="ww-lapse-"))
        self.addCleanup(shutil.rmtree, root, True)
        pix = root / "pix"
        vid = root / "vid"
        pix.mkdir()
        vid.mkdir()
        image = pix / "2024-10-20-06-43-02.jpg"
        image.write_text("still", encoding="utf-8")
        svc._camera_folder = pix
        svc._extension = ".jpg"
        svc._timelapse_folder = vid
        svc._video_ext = ".mp4"

        def encode(_day, _images):
            (vid / "2024-10-20.mp4").write_text("video", encoding="utf-8")
            return True

        with patch.object(NasTarget, "pull_prefix", return_value=False), patch.object(
            svc, "_encode", side_effect=encode
        ), patch.object(NasTarget, "send", return_value=False):
            svc._build(date(2024, 10, 20))
        self.assertTrue(image.is_file())
        self.assertTrue((vid / "2024-10-20.mp4").is_file())

    def test_unreachable_day_is_retried_later(self):
        svc = TimelapseSvc()
        root = Path(tempfile.mkdtemp(prefix="ww-lapse-"))
        self.addCleanup(shutil.rmtree, root, True)
        pix = root / "pix"
        vid = root / "vid"
        pix.mkdir()
        vid.mkdir()
        svc._camera_folder = pix
        svc._extension = ".jpg"
        svc._timelapse_folder = vid
        svc._video_ext = ".mp4"
        missed = date(2024, 10, 20)
        with patch.object(NasTarget, "pull_prefix", return_value=False):
            self.assertIsNone(svc._assemble(missed))
        self.assertIn(missed, svc._read_pending())
        with patch.object(svc, "_read_pending", return_value={missed}):
            self.assertIn(missed, svc._days())

    def _media(self, svc: TimelapseSvc):
        root = Path(tempfile.mkdtemp(prefix="ww-lapse-"))
        self.addCleanup(shutil.rmtree, root, True)
        pix = root / "pix"
        vid = root / "vid"
        pix.mkdir()
        vid.mkdir()
        svc._camera_folder = pix
        svc._extension = ".jpg"
        svc._timelapse_folder = vid
        svc._video_ext = ".mp4"
        return pix, vid

    def test_days_include_older_local_pictures(self):
        svc = TimelapseSvc()
        pix, _vid = self._media(svc)
        (pix / "2020-01-02-03-04-05.jpg").write_text("old", encoding="utf-8")
        (pix / "current.jpg").write_text("preview", encoding="utf-8")
        days = svc._days()
        self.assertIn(date(2020, 1, 2), days)
        self.assertNotIn(date.today(), days)

    def test_pull_fills_the_encode_folder(self):
        svc = TimelapseSvc()
        pix, _vid = self._media(svc)
        local = pix / "2024-10-20-06-43-02.jpg"
        local.write_text("local", encoding="utf-8")
        day = date(2024, 10, 20)

        def pull(_relative, _prefix, dest):
            (dest / "2024-10-20-07-00-00.jpg").write_text("nas", encoding="utf-8")
            return True

        with patch.object(NasTarget, "pull_prefix", side_effect=pull):
            work = svc._assemble(day)
        self.addCleanup(shutil.rmtree, work, True)
        self.assertEqual((work / local.name).read_text(encoding="utf-8"), "local")
        self.assertEqual((work / "2024-10-20-07-00-00.jpg").read_text(encoding="utf-8"), "nas")

    def test_empty_share_forgets_a_pending_day(self):
        svc = TimelapseSvc()
        self._media(svc)
        day = date(2024, 10, 20)
        svc._note_pending(day, True)
        with patch.object(NasTarget, "pull_prefix", return_value=True):
            self.assertIsNone(svc._assemble(day))
        self.assertNotIn(day, svc._read_pending())

    def test_successful_video_clears_a_pending_day(self):
        svc = TimelapseSvc()
        pix, vid = self._media(svc)
        image = pix / "2024-10-20-06-43-02.jpg"
        image.write_text("still", encoding="utf-8")
        day = date(2024, 10, 20)
        svc._note_pending(day, True)

        def encode(_day, _images):
            (vid / "2024-10-20.mp4").write_text("video", encoding="utf-8")
            return True

        with patch.object(NasTarget, "pull_prefix", return_value=False), patch.object(
            svc, "_encode", side_effect=encode
        ), patch.object(NasTarget, "send", return_value=True):
            svc._build(day)
        self.assertNotIn(day, svc._read_pending())
        self.assertFalse(image.exists())

    def test_retry_videos_removes_a_copied_file_and_keeps_a_failed_one(self):
        svc = TimelapseSvc()
        _pix, vid = self._media(svc)
        copied = vid / "2024-10-20.mp4"
        failed = vid / "2024-10-21.mp4"
        undated = vid / "clip.mp4"
        copied.write_text("a", encoding="utf-8")
        failed.write_text("b", encoding="utf-8")
        undated.write_text("c", encoding="utf-8")

        def send(*args, **_kwargs):
            files = next(arg for arg in args if isinstance(arg, list))
            return files[0].name == "2024-10-20.mp4"

        with patch.object(NasTarget, "send", side_effect=send):
            svc._retry_videos()
        self.assertFalse(copied.exists())
        self.assertTrue(failed.is_file())
        self.assertTrue(undated.is_file())

    def test_pending_file_ignores_a_bad_line(self):
        svc = TimelapseSvc()
        _pix, vid = self._media(svc)
        (vid / TimelapseSvc.PENDING).write_text("not-a-date\n2024-10-20\n", encoding="utf-8")
        self.assertEqual({date(2024, 10, 20)}, svc._read_pending())