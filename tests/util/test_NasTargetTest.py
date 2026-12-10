import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from conf.AppConfig import AppConfig
from util.NasTarget import NasTarget

_NFS = "36 35 0:32 / /mnt/backup/weather rw,relatime - nfs4 10.0.0.2:/weather rw\n"


class NasTargetTest(unittest.TestCase):

    def setUp(self):
        NasTarget.inst = None
        NasTarget.inited = False
        self.target = NasTarget()
        self.target._folder = Path("/mnt/backup/weather")
        self.target._push_path.unlink(missing_ok=True)
        self._saved_mountinfo = NasTarget.MOUNTINFO

    def tearDown(self):
        self.target._push_path.unlink(missing_ok=True)
        NasTarget.MOUNTINFO = self._saved_mountinfo
        NasTarget.inst = None
        NasTarget.inited = False

    def test_status_reports_nfs_mount_and_push(self):
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as handle:
            handle.write(_NFS)
            info = handle.name
        self.addCleanup(Path(info).unlink, missing_ok=True)
        NasTarget.MOUNTINFO = info
        self.target.note_push(True)
        body = self.target.status()
        self.assertTrue(body["mounted"])
        self.assertEqual("nfs4", body["fstype"])
        self.assertTrue(body["last_push"]["ok"])
        self.assertTrue(body["last_push"]["time"].endswith("+00:00"))

    def test_push_record_is_readable_by_another_instance(self):
        self.target.note_push(False)
        NasTarget.inst = None
        NasTarget.inited = False
        again = NasTarget()
        again._folder = Path("/mnt/backup/weather")
        self.assertFalse(again.status()["last_push"]["ok"])

    def test_missing_mountinfo_is_unmounted(self):
        NasTarget.MOUNTINFO = "/tmp/weatherwatch-missing-mountinfo"
        body = self.target.status()
        self.assertFalse(body["mounted"])
        self.assertIsNone(body["fstype"])
        self.assertIsNone(body["last_push"])

    def test_send_when_unmounted_does_not_copy_or_delete(self):
        backup = AppConfig().backup
        saved_mount = backup.require_mount
        saved_folder = backup.__dict__["folder"]
        image = Path(tempfile.mkdtemp(prefix="ww-still-")) / "2026-12-09-14-07-24.jpg"
        image.write_text("still", encoding="utf-8")
        self.addCleanup(lambda: image.unlink(missing_ok=True))
        try:
            backup.__dict__["require_mount"] = True
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as handle:
                handle.write("")
                NasTarget.MOUNTINFO = handle.name
            self.addCleanup(Path(NasTarget.MOUNTINFO).unlink, missing_ok=True)
            with patch.object(self.target._rsync, "copy_names") as copy, patch("util.NasTarget.Emailer"):
                self.assertFalse(self.target.send([image], "pix/2026"))
            copy.assert_not_called()
            self.assertTrue(image.is_file())
            self.assertFalse(self.target.status()["last_push"]["ok"])
        finally:
            backup.__dict__["require_mount"] = saved_mount
            backup.__dict__["folder"] = saved_folder

    def test_send_creates_a_missing_year_folder_for_pictures_and_videos(self):
        backup = AppConfig().backup
        saved_mount = backup.require_mount
        saved_folder = backup.__dict__["folder"]
        root = Path(tempfile.mkdtemp(prefix="ww-year-"))
        local = Path(tempfile.mkdtemp(prefix="ww-year-src-"))
        self.addCleanup(shutil.rmtree, root, True)
        self.addCleanup(shutil.rmtree, local, True)
        image = local / "2026-01-01-00-00-00.jpg"
        video = local / "2026-01-01.mp4"
        image.write_text("still", encoding="utf-8")
        video.write_text("video", encoding="utf-8")
        try:
            backup.__dict__["require_mount"] = False
            backup.__dict__["folder"] = str(root)
            self.assertFalse((root / "pix" / "2026").exists())
            self.assertFalse((root / "vid" / "2026").exists())
            self.assertTrue(self.target.send([image], "pix/2026"))
            self.assertTrue(self.target.send([video], "vid/2026"))
            self.assertTrue((root / "pix" / "2026" / image.name).is_file())
            self.assertTrue((root / "vid" / "2026" / video.name).is_file())
        finally:
            backup.__dict__["require_mount"] = saved_mount
            backup.__dict__["folder"] = saved_folder

    def test_send_keeps_the_file_when_the_year_folder_cannot_be_created(self):
        image = Path(tempfile.mkdtemp(prefix="ww-still-")) / "2026-12-09-14-07-24.jpg"
        image.write_text("still", encoding="utf-8")
        self.addCleanup(shutil.rmtree, image.parent, True)
        with patch.object(self.target, "make_dir", return_value=False), patch.object(
            self.target._rsync, "copy_names"
        ) as copy, patch("util.NasTarget.Emailer"):
            self.assertFalse(self.target.send([image], "pix/2026", ready=True))
        copy.assert_not_called()
        self.assertTrue(image.is_file())
        self.assertFalse(self.target.status()["last_push"]["ok"])

    def test_pull_prefix_copies_one_day(self):
        backup = AppConfig().backup
        saved_mount = backup.require_mount
        saved_folder = backup.__dict__["folder"]
        root = Path(tempfile.mkdtemp(prefix="ww-pull-"))
        dest = Path(tempfile.mkdtemp(prefix="ww-pull-dest-"))
        self.addCleanup(shutil.rmtree, root, True)
        self.addCleanup(shutil.rmtree, dest, True)
        year = root / "pix" / "2026"
        year.mkdir(parents=True)
        (year / "2026-12-09-01-00-00.jpg").write_text("day", encoding="utf-8")
        (year / "2026-12-10-01-00-00.jpg").write_text("next", encoding="utf-8")
        try:
            backup.__dict__["require_mount"] = False
            backup.__dict__["folder"] = str(root)
            self.assertTrue(self.target.pull_prefix("pix/2026", "2026-12-09", dest))
            self.assertEqual((dest / "2026-12-09-01-00-00.jpg").read_text(encoding="utf-8"), "day")
            self.assertFalse((dest / "2026-12-10-01-00-00.jpg").exists())
        finally:
            backup.__dict__["require_mount"] = saved_mount
            backup.__dict__["folder"] = saved_folder

    def test_pull_prefix_when_unmounted_does_not_copy(self):
        dest = Path(tempfile.mkdtemp(prefix="ww-pull-off-"))
        self.addCleanup(shutil.rmtree, dest, True)
        with patch.object(self.target, "ensure_ready", return_value=False), patch.object(
            self.target._rsync, "copy_filtered"
        ) as copy:
            self.assertFalse(self.target.pull_prefix("pix/2026", "2026-12-09", dest))
        copy.assert_not_called()

    def test_release_keeps_files_when_purge_is_disabled(self):
        backup = AppConfig().backup
        saved = backup.purge_enable
        image = Path(tempfile.mkdtemp(prefix="ww-keep-")) / "2026-12-09-14-07-24.jpg"
        image.write_text("still", encoding="utf-8")
        self.addCleanup(shutil.rmtree, image.parent, True)
        try:
            backup.__dict__["purge"]["enable"] = False
            self.target.release([image])
            self.assertTrue(image.is_file())
        finally:
            backup.__dict__["purge"]["enable"] = saved
