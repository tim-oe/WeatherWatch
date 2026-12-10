from datetime import datetime, timedelta
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import glob
from unittest.mock import patch

from camera.Camera import Camera
from camera.Timelapse import Timelapse
from conf.AppConfig import AppConfig
from conf.CameraConfig import CameraConfig
from conf.BackupConfig import BackupConfig
from conf.TimelapseConfig import TimelapseConfig
from svc.BackupSvc import BackupSvc, mount_fstype
from util.NasTarget import NasTarget

class BackupSvcTest(unittest.TestCase):

    def setup_method(self, test_method):
        print(f"test setup {test_method}")
            
        self.svc: BackupSvc = BackupSvc()

        self.cc: CameraConfig = AppConfig().camera
        self.tlc: TimelapseConfig = AppConfig().timelapse
        self.fbc: BackupConfig = AppConfig().backup
        self.fbc.folder.mkdir(parents=True, exist_ok=True)
        # init folders
        self.camera: Camera = Camera()
        self.timelapse: Timelapse = Timelapse()
        
        self.purge()

    def teardown_method(self, test_method):
        self.purge()
        self._clear_local()

    def _clear_local(self):
        for src, dest in ((Path("tests/data/img"), self.cc.folder), (Path("tests/data/vids"), self.tlc.folder)):
            if not src.is_dir() or not dest.is_dir():
                continue
            for name in src.iterdir():
                target = dest / name.name
                if target.is_file():
                    target.unlink()
        
    def purge(self):
        if not self.fbc.folder.exists():
            return
        for child in self.fbc.folder.iterdir():
            if child.is_dir():
                shutil.rmtree(child)
            elif child.is_file():
                child.unlink()

    def setup_files(self, offset: int):
        test_dir = Path("tests/data/img")
        cutoff_date = datetime.now() - timedelta(days=self.fbc.img_old + offset)
        diff_dayz = (datetime.now() - cutoff_date).days
        print(f"is older {(cutoff_date < datetime.now())}")
        print(f"img diff [{diff_dayz}] old [{self.fbc.img_old}]")
        print(f"img now {datetime.now()} then {cutoff_date}")
       
        self.assertTrue(self.cc.folder.is_dir())

        for f in test_dir.iterdir():
            print(f.absolute())
            if(f.is_file):
                print(f"copy img {f.absolute()}")
                shutil.copy(f, self.cc.folder)

        for f in self.cc.folder.iterdir():
            if(f.is_file):
                os.utime(f, (cutoff_date.timestamp(), cutoff_date.timestamp()))

        test_dir = Path("tests/data/vids")       
        cutoff_date = datetime.now() - timedelta(days=self.fbc.vid_old + offset)
        diff_dayz = (datetime.now() - cutoff_date).days
        print(f"is older {(cutoff_date < datetime.now())}")
        print(f"img diff [{diff_dayz}] old [{self.fbc.vid_old}]")
        print(f"vid now {datetime.now()} then {cutoff_date}")

        for f in test_dir.iterdir():
            if(f.is_file):
                print(f"copy vid {f.absolute()}")
                shutil.copy(f, self.tlc.folder)

        for f in self.tlc.folder.iterdir():
            if(f.is_file):
                os.utime(f, (cutoff_date.timestamp(), cutoff_date.timestamp()))

    def test_file_purge(self):
        self.setup_files(1)
                
        self.svc.camera()

        still_dir = self.fbc.folder / "pix" / "2024"
        self.assertTrue(still_dir.is_dir())
        self.assertTrue(any(still_dir.glob("2024-10-20*.jpg")))
        self.assertFalse((self.fbc.folder / "pix" / "current.jpg").exists())
        self.assertEqual(0, len(glob.glob(str(self.cc.folder / "2024-*"))))

        vid_dir = self.fbc.folder / "vid" / "2024"
        self.assertTrue((vid_dir / "2024-11-12.mp4").is_file())
        self.assertFalse((self.tlc.folder / "2024-11-12.mp4").exists())

    def test_failed_copy_keeps_local_files(self):
        self.setup_files(-1)

        with patch.object(NasTarget, "send", return_value=False):
            self.svc.camera()

        self.assertGreater(len(glob.glob(str(self.cc.folder / "2024-*"))), 0)
        self.assertTrue((self.tlc.folder / "2024-11-12.mp4").is_file())


class BackupSvcGateTest(unittest.TestCase):

    def setUp(self):
        self.svc = BackupSvc()
        self.folder = self.svc._backup_config.folder
        self.folder.mkdir(parents=True, exist_ok=True)
        self._require = self.svc._backup_config.require_mount
        self._folder_value = self.svc._backup_config.__dict__["folder"]
        self._pix_value = self.svc._camera_config.__dict__["folder"]
        self._vid_value = self.svc._timelapse_config.__dict__["folder"]
        NasTarget.inst = None
        NasTarget.inited = False
        NasTarget()._dest_alerted = False

    def tearDown(self):
        self.svc._backup_config.__dict__["require_mount"] = self._require
        self.svc._backup_config.__dict__["folder"] = self._folder_value
        self.svc._camera_config.__dict__["folder"] = self._pix_value
        self.svc._timelapse_config.__dict__["folder"] = self._vid_value
        NasTarget.inst = None
        NasTarget.inited = False

    def _temp_media(self):
        root = Path(tempfile.mkdtemp(prefix="ww-backup-"))
        self.addCleanup(shutil.rmtree, root, True)
        pix = root / "pix"
        vid = root / "vid"
        pix.mkdir()
        vid.mkdir()
        self.svc._camera_config.__dict__["folder"] = str(pix)
        self.svc._timelapse_config.__dict__["folder"] = str(vid)
        return pix, vid

    def _mountinfo(self, text: str) -> str:
        handle, name = tempfile.mkstemp(prefix="ww-mountinfo-")
        os.close(handle)
        path = Path(name)
        path.write_text(text, encoding="utf-8")
        self.addCleanup(path.unlink, missing_ok=True)
        return str(path)

    def test_not_mounted_skips_archive(self):
        self.svc._backup_config.__dict__["require_mount"] = True
        mount = self._mountinfo("")
        with patch.object(NasTarget, "MOUNTINFO", mount), patch.object(NasTarget, "send") as send, patch(
            "util.NasTarget.Emailer"
        ) as emailer:
            self.svc.camera()
            self.svc.camera()
        send.assert_not_called()
        emailer.return_value.send_alert.assert_called_once()
        self.assertIn("unmounted", emailer.return_value.send_alert.call_args.args[1])
        self.assertFalse(NasTarget().status()["last_push"]["ok"])

    def test_wrong_fstype_skips_archive(self):
        self.svc._backup_config.__dict__["require_mount"] = True
        mount = self._mountinfo("1 0 8:1 / / rw - ext4 /dev/root rw\n")
        with patch.object(NasTarget, "MOUNTINFO", mount), patch.object(NasTarget, "send") as send:
            ready = NasTarget().ensure_ready()
        self.assertFalse(ready)
        send.assert_not_called()

    def test_longest_mount_prefix_wins_without_resolving_path(self):
        mountinfo = "\n".join(
            [
                "1 0 8:1 / / rw - ext4 /dev/root rw",
                "2 1 0:1 / /mnt/backup rw - nfs server:/backup rw",
            ]
        )
        self.assertEqual("nfs", mount_fstype("/mnt/backup/weather", mountinfo))
        self.svc._backup_config.__dict__["require_mount"] = True
        self.svc._backup_config.__dict__["folder"] = "/mnt/backup/weather"
        mount = self._mountinfo(mountinfo)
        ok = subprocess.CompletedProcess(args=["probe"], returncode=0)
        with patch.object(NasTarget, "MOUNTINFO", mount), patch.object(
            Path, "resolve", side_effect=AssertionError("filesystem resolution used")
        ), patch("util.NasTarget.subprocess.run", return_value=ok):
            self.assertTrue(NasTarget().ensure_ready())

    def test_probe_timeout_skips_archive(self):
        self.svc._backup_config.__dict__["require_mount"] = True
        mount = self._mountinfo("1 0 0:1 / / rw - nfs server:/export rw\n")

        def timed_out(*_args, **_kwargs):
            raise subprocess.TimeoutExpired(cmd="touch", timeout=10)

        with patch.object(NasTarget, "MOUNTINFO", mount), patch("util.NasTarget.subprocess.run", side_effect=timed_out):
            self.assertFalse(NasTarget().ensure_ready())

    def test_not_writable_skips_archive(self):
        self.svc._backup_config.__dict__["require_mount"] = True
        mount = self._mountinfo("1 0 0:1 / / rw - nfs server:/export rw\n")
        failed = subprocess.CompletedProcess(args=["touch"], returncode=1)
        with patch.object(NasTarget, "MOUNTINFO", mount), patch("util.NasTarget.subprocess.run", return_value=failed):
            self.assertFalse(NasTarget().ensure_ready())

    def test_require_mount_false_bypasses_fstype(self):
        self.svc._backup_config.__dict__["require_mount"] = False
        mount = self._mountinfo("1 0 8:1 / / rw - ext4 /dev/root rw\n")
        ok = subprocess.CompletedProcess(args=["touch"], returncode=0)
        pix, _vid = self._temp_media()
        image = pix / "2024-10-20-06-43-02.jpg"
        image.write_text("still", encoding="utf-8")
        with patch.object(NasTarget, "MOUNTINFO", mount), patch("util.NasTarget.subprocess.run", return_value=ok), patch.object(
            NasTarget, "send", return_value=True
        ) as send:
            self.svc.camera()
        send.assert_called()
        self.assertFalse(image.exists())
        self.assertTrue(NasTarget().status()["last_push"]["ok"])

    def test_probe_creates_directory_in_timeout_protected_subprocess(self):
        ok = subprocess.CompletedProcess(args=["probe"], returncode=0)
        with patch("util.NasTarget.subprocess.run", return_value=ok) as run:
            self.assertTrue(NasTarget()._probe_writable(Path("/unreachable/backup")))
        self.assertEqual(["mkdir", "-p", "/unreachable/backup"], run.call_args_list[0].args[0])
        self.assertEqual(["touch", "/unreachable/backup/.ww-backup-probe"], run.call_args_list[1].args[0])
        self.assertEqual(["unlink", "/unreachable/backup/.ww-backup-probe"], run.call_args_list[2].args[0])

    def test_archive_failure_skips_purge(self):
        self.svc._backup_config.__dict__["require_mount"] = False
        ok = subprocess.CompletedProcess(args=["touch"], returncode=0)
        pix, _vid = self._temp_media()
        image = pix / "2025-06-01-00-00-00.jpg"
        image.write_text("still", encoding="utf-8")
        with patch("util.NasTarget.subprocess.run", return_value=ok), patch.object(NasTarget, "send", return_value=False):
            self.svc.camera()
        self.assertTrue(image.is_file())
        self.assertFalse(NasTarget().status()["last_push"]["ok"])

    def test_partial_group_keeps_the_failed_year(self):
        self.svc._backup_config.__dict__["require_mount"] = False
        ok = subprocess.CompletedProcess(args=["touch"], returncode=0)
        pix, _vid = self._temp_media()
        older = pix / "2024-01-01-00-00-00.jpg"
        newer = pix / "2025-01-01-00-00-00.jpg"
        older.write_text("old", encoding="utf-8")
        newer.write_text("new", encoding="utf-8")

        def copied(*args, **kwargs):
            relative = kwargs.get("relative", args[-1])
            return str(relative).endswith("2024")

        with patch("util.NasTarget.subprocess.run", return_value=ok), patch.object(NasTarget, "send", side_effect=copied):
            self.svc.camera()
        self.assertFalse(older.exists())
        self.assertTrue(newer.is_file())

    def test_undated_names_stay_local(self):
        self.svc._backup_config.__dict__["require_mount"] = False
        ok = subprocess.CompletedProcess(args=["touch"], returncode=0)
        pix, _vid = self._temp_media()
        dated = pix / "2024-05-01-00-00-00.jpg"
        preview = pix / "current.jpg"
        notes = pix / "notes.txt"
        dated.write_text("still", encoding="utf-8")
        preview.write_text("preview", encoding="utf-8")
        notes.write_text("notes", encoding="utf-8")
        sent = []

        def record(*args, **kwargs):
            sent.append(kwargs.get("relative", args[-1]))
            return True

        with patch("util.NasTarget.subprocess.run", return_value=ok), patch.object(NasTarget, "send", side_effect=record):
            self.svc.camera()
        self.assertEqual(sent, ["pix/2024"])
        self.assertFalse(dated.exists())
        self.assertTrue(preview.is_file())
        self.assertTrue(notes.is_file())


