import json
import os
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path

from conf.AppConfig import AppConfig
from py_singleton import singleton
from util.Emailer import Emailer
from util.Logger import logger
from util.MountInfo import NFS_TYPES, mount_fstype
from util.Rsync import Rsync

__all__ = ["NasTarget"]


def _absolute_path(path: Path) -> Path:
    """Return an absolute lexical path without touching the filesystem."""
    return Path(os.path.abspath(os.path.expanduser(str(path))))


@logger
@singleton
class NasTarget:
    """
    NAS mount state and isolated copies onto the backup share
    """

    MOUNTINFO = "/proc/self/mountinfo"
    PROBE_TIMEOUT = 10
    FILE_TIMEOUT = 120
    PULL_TIMEOUT = 180

    def __init__(self):
        """
        ctor
        :param self: this
        """
        config = AppConfig()
        self._folder = config.backup.folder
        self._require_mount = config.backup.require_mount
        self._push_path = config.spool.folder / ".nas_push.json"
        self._last_lock = threading.Lock()
        self._dest_alerted = False
        self._rsync = Rsync()

    def note_push(self, ok: bool):
        """
        record the result of a push to the backup share
        :param self: this
        :param ok: whether the push succeeded
        """
        recorded = {"time": datetime.now(timezone.utc).isoformat(), "ok": bool(ok)}
        temporary = self._push_path.with_name(self._push_path.name + ".tmp")
        with self._last_lock:
            self._push_path.parent.mkdir(parents=True, exist_ok=True)
            with temporary.open("w", encoding="utf-8") as handle:
                json.dump(recorded, handle)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self._push_path)

    def status(self) -> dict:
        """
        mount state of the backup folder and the last recorded push
        :param self: this
        :return: mounted, fstype, and last_push
        """
        fstype = self._fstype()
        return {"mounted": fstype in NFS_TYPES, "fstype": fstype, "last_push": self._read_push()}

    def ensure_ready(self) -> bool:
        """
        destination is a writable nfs mount, unless require_mount is off
        :param self: this
        :return: True when a copy may start
        """
        self._use_config()
        resolved = _absolute_path(self._folder)
        if self._require_mount:
            try:
                mountinfo = Path(self.MOUNTINFO).read_text(encoding="utf-8")
            except OSError:
                self._alert(f"backup folder '{self._folder}' mount info is unreadable, expected nfs")
                return False
            fstype = mount_fstype(str(resolved), mountinfo)
            if fstype not in NFS_TYPES:
                shown = fstype if fstype is not None else "unmounted"
                self._alert(f"backup folder '{self._folder}' resolved to '{resolved}' on '{shown}', expected nfs")
                return False
        if not self._probe_writable(resolved):
            self._alert(f"backup folder '{self._folder}' resolved to '{resolved}' is not writable")
            return False
        self._dest_alerted = False
        return True

    def send(self, files: list[Path], relative: str, timeout: float | None = None, ready: bool | None = None) -> bool:
        """
        copy files into one folder on the share
        a failed copy leaves every local file in place
        :param self: this
        :param files: local files that share one destination folder
        :param relative: path under the backup folder
        :param timeout: rsync timeout in seconds
        :param ready: True when the caller already checked the destination
        :return: True when rsync exits 0
        """
        if not files:
            return True
        if ready is False or (ready is None and not self.ensure_ready()):
            self.note_push(False)
            return False
        dest = _absolute_path(self._folder / relative)
        if not self.make_dir(dest):
            self._alert(f"backup folder '{dest}' could not be created")
            self.note_push(False)
            return False
        limit = self._timeout(len(files), timeout)
        copied = self._rsync.copy_names(files[0].parent, [item.name for item in files], dest, limit)
        if not copied:
            self._alert(f"copy to '{relative}' failed")
            self.note_push(False)
            return False
        self._dest_alerted = False
        self.note_push(True)
        return True

    def pull_prefix(self, relative: str, prefix: str, dest: Path) -> bool:
        """
        copy names starting with prefix from the share into a local folder
        :param self: this
        :param relative: path under the backup folder
        :param prefix: file name prefix, a date stamp
        :param dest: local directory
        :return: True when rsync exits 0
        """
        if not self.ensure_ready():
            return False
        source = _absolute_path(self._folder / relative)
        try:
            dest.mkdir(parents=True, exist_ok=True)
        except OSError:
            self.logger.exception("failed to create %s", dest)
            return False
        return self._rsync.copy_filtered(source, dest, prefix, self.PULL_TIMEOUT)

    def release(self, files: list[Path]):
        """
        remove local files after a successful copy
        :param self: this
        :param files: files safe to delete
        """
        if not AppConfig().backup.purge_enable:
            return
        for item in files:
            try:
                item.unlink(missing_ok=True)
            except OSError:
                self.logger.exception("failed to remove %s", item)

    def make_dir(self, folder: Path) -> bool:
        """
        create a directory in a killable subprocess
        :param self: this
        :param folder: directory to create
        :return: True when mkdir exits 0
        """
        try:
            created = subprocess.run(["mkdir", "-p", str(folder)], timeout=self.PROBE_TIMEOUT, check=False)
            return created.returncode == 0
        except (subprocess.TimeoutExpired, OSError):
            return False

    def _use_config(self):
        """
        pick up backup folder changes made after this singleton was created
        :param self: this
        """
        backup = AppConfig().backup
        self._folder = backup.folder
        self._require_mount = backup.require_mount

    def _timeout(self, count: int, timeout: float | None) -> float:
        """
        rsync limit for one file or a leftover group
        :param self: this
        :param count: number of files in the copy
        :param timeout: caller override
        :return: seconds
        """
        if timeout is not None:
            return timeout
        if count > 1:
            return Rsync.ARCHIVE_TIMEOUT
        return self.FILE_TIMEOUT

    def _probe_writable(self, folder: Path) -> bool:
        """
        touch and unlink a probe file in a killable subprocess
        :param self: this
        :param folder: directory to probe
        :return: True when both steps finish in time
        """
        probe = str(folder / ".ww-backup-probe")
        try:
            created = subprocess.run(["mkdir", "-p", str(folder)], timeout=self.PROBE_TIMEOUT, check=False)
            if created.returncode != 0:
                return False
            touched = subprocess.run(["touch", probe], timeout=self.PROBE_TIMEOUT, check=False)
            if touched.returncode != 0:
                return False
            removed = subprocess.run(["unlink", probe], timeout=self.PROBE_TIMEOUT, check=False)
            return removed.returncode == 0
        except subprocess.TimeoutExpired:
            return False
        except OSError:
            return False

    def _alert(self, message: str):
        """
        log and email once per failure streak
        :param self: this
        :param message: the failure detail
        """
        self.logger.error(message)
        if self._dest_alerted:
            return
        self._dest_alerted = True
        Emailer().send_alert("Camera backup destination not ready", message)

    def _read_push(self) -> dict | None:
        """
        last push written for the status API process
        :param self: this
        :return: time and ok, or None when nothing has been recorded
        """
        try:
            body = json.loads(self._push_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError):
            return None
        if not isinstance(body, dict) or "time" not in body or "ok" not in body:
            return None
        return {"time": body["time"], "ok": bool(body["ok"])}

    def _fstype(self) -> str | None:
        """
        filesystem type covering the backup folder
        :param self: this
        :return: the fstype, or None when mountinfo cannot be read
        """
        resolved = os.path.abspath(os.path.expanduser(str(self._folder)))
        try:
            mountinfo = Path(self.MOUNTINFO).read_text(encoding="utf-8")
        except OSError:
            self.logger.warning("mountinfo unreadable at %s", self.MOUNTINFO)
            return None
        return mount_fstype(resolved, mountinfo)
