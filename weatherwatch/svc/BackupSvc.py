from pathlib import Path

from conf.AppConfig import AppConfig
from conf.BackupConfig import BackupConfig
from conf.CameraConfig import CameraConfig
from conf.TimelapseConfig import TimelapseConfig
from py_singleton import singleton
from util.Logger import logger
from util.MediaLayout import picture_dir, video_dir
from util.MountInfo import mount_fstype
from util.NasTarget import NasTarget

__all__ = ["BackupSvc", "mount_fstype"]


@logger
@singleton
class BackupSvc:
    """
    catch-up copy of pictures and videos the capture-time push left behind
    a file is removed only after its own copy succeeds
    """

    def __init__(self):
        """
        ctor
        :param self: this
        """
        self._camera_config: CameraConfig = AppConfig().camera
        self._timelapse_config: TimelapseConfig = AppConfig().timelapse
        self._backup_config: BackupConfig = AppConfig().backup

    def camera(self):
        """
        copy local media that has not reached the share yet
        :param self: this
        """
        if not self._backup_config.file_enable:
            return
        target = NasTarget()
        if not target.ensure_ready():
            target.note_push(False)
            return
        results = []
        if self._camera_config.enable:
            results.append(self._relay(self._camera_config.folder, picture_dir))
        if self._timelapse_config.enable:
            results.append(self._relay(self._timelapse_config.folder, video_dir))
        if results:
            target.note_push(all(results))

    def _relay(self, folder: Path, classify) -> bool:
        """
        copy each year group, then delete that group
        :param self: this
        :param folder: flat local folder
        :param classify: file name to relative destination
        :return: True when every dated file was copied
        """
        if not folder.is_dir():
            return True
        groups: dict[str, list[Path]] = {}
        preview = f"current{self._camera_config.extension}"
        for entry in folder.iterdir():
            if not entry.is_file() or entry.name.startswith(".") or entry.name == preview:
                continue
            relative = classify(entry.name)
            if relative is None:
                self.logger.error("keeping %s; name has no date", entry.name)
                continue
            groups.setdefault(relative, []).append(entry)
        target = NasTarget()
        ok = True
        for relative, files in sorted(groups.items()):
            if target.send(files, relative, ready=True):
                target.release(files)
            else:
                self.logger.error("archive failed; keeping %s", relative)
                ok = False
        return ok
