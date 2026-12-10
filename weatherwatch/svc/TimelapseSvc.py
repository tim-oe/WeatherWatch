import shutil
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path
from subprocess import Popen, TimeoutExpired

from conf.AppConfig import AppConfig
from py_singleton import singleton
from util.Converter import Converter
from util.Logger import logger
from util.MediaLayout import file_date, picture_dir, video_dir
from util.NasTarget import NasTarget

__all__ = ["TimelapseSvc"]


@logger
@singleton
class TimelapseSvc:
    """
    currently encountering resource leak
    memory is not always freeing after video creation
    trying subprocess as restarting svc clears mem

    pictures are encoded from a temp folder so a catch-up copy can remove
    the local originals without pulling them out from under opencv
    the video is removed only after its own copy succeeds
    """

    ON_POSIX = "posix" in sys.builtin_module_names

    CMD = [sys.executable, "weatherwatch/timelapse.py"]
    PENDING = ".lapse_pending"

    def __init__(self):
        """
        ctor
        :param self: this
        """
        config = AppConfig()
        self._camera_folder = config.camera.folder
        self._extension = config.camera.extension
        self._timelapse_folder = config.timelapse.folder
        self._video_ext = config.timelapse.extension

    def process(self):
        """
        service entry point
        :param self: this
        """
        start_monotonic = time.monotonic()
        try:
            for day in self._days():
                self._build(day)
            self._retry_videos()
        except Exception:
            self.logger.exception("timelapse processing failed")
        self.logger.info("timelapse processing complete  duration %s", Converter.duration_seconds(start_monotonic))

    def _days(self) -> list[date]:
        """
        yesterday, plus any older day that still has local pictures
        :param self: this
        :return: dates to encode, oldest first
        """
        today = date.today()
        found = {today - timedelta(days=1)}
        found.update(day for day in self._read_pending() if day < today)
        if self._camera_folder.is_dir():
            for image in self._camera_folder.glob(f"*{self._extension}"):
                stamped = file_date(image.name)
                if stamped is not None and stamped < today:
                    found.add(stamped)
        return sorted(found)

    def _build(self, day: date):
        """
        encode one day and copy the result
        :param self: this
        :param day: the calendar day
        """
        work = self._assemble(day)
        if work is None:
            return
        try:
            if not self._encode(day, work):
                return
            self._publish_images(day)
            published = self._publish_video(day)
            if published or self._video(day).is_file():
                self._note_pending(day, False)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _assemble(self, day: date) -> Path | None:
        """
        local leftovers plus that day's files from the share
        :param self: this
        :param day: the calendar day
        :return: temp folder of pictures, or None when there are none
        """
        work = Path(tempfile.mkdtemp(prefix="ww-lapse-"))
        for image in self._images(day):
            shutil.copy(image, work / image.name)
        relative = picture_dir(f"{day.isoformat()}.jpg")
        pulled = False
        if relative is not None:
            pulled = NasTarget().pull_prefix(relative, day.isoformat(), work)
        stamp = day.strftime("%Y-%m-%d")
        if any(work.glob(f"{stamp}*")):
            if not pulled:
                self.logger.info("building %s from local pictures", stamp)
            return work
        shutil.rmtree(work, ignore_errors=True)
        self._note_pending(day, not pulled)
        if pulled:
            self.logger.warning("no pictures for %s", stamp)
        else:
            self.logger.warning("no pictures for %s; will retry when the nas is back", stamp)
        return None

    def _encode(self, day: date, images: Path) -> bool:
        """
        run the timelapse subprocess against a local image folder
        :param self: this
        :param day: the calendar day
        :param images: folder of stills
        :return: True when the process exits 0
        """
        cmd = list(self.CMD)
        cmd.extend([day.isoformat(), str(images), str(self._timelapse_folder)])
        with Popen(cmd, close_fds=self.ON_POSIX) as process:
            try:
                process.wait(timeout=60 * 15)
            except TimeoutExpired:
                self.logger.exception("process timed out")
                process.kill()
                process.wait()
                return False
        return process.returncode == 0

    def _publish_images(self, day: date):
        """
        copy pictures that are still local, then remove them
        :param self: this
        :param day: the calendar day
        """
        images = self._images(day)
        if not images:
            return
        relative = picture_dir(images[0].name)
        if relative is None:
            return
        target = NasTarget()
        if target.send(images, relative):
            target.release(images)

    def _publish_video(self, day: date) -> bool:
        """
        copy one video, then remove it
        :param self: this
        :param day: the calendar day
        :return: True when the copy succeeded
        """
        video = self._video(day)
        relative = video_dir(video.name)
        if not video.is_file() or relative is None:
            return False
        target = NasTarget()
        if not target.send([video], relative):
            return False
        target.release([video])
        return True

    def _retry_videos(self):
        """
        copy videos left behind by an earlier outage
        :param self: this
        """
        if not self._timelapse_folder.is_dir():
            return
        for video in sorted(self._timelapse_folder.glob(f"*{self._video_ext}")):
            relative = video_dir(video.name)
            if relative is None or not video.is_file():
                continue
            target = NasTarget()
            if target.send([video], relative):
                target.release([video])

    def _pending_path(self) -> Path:
        """
        dates whose video could not be built because the share was unreachable
        :param self: this
        :return: the pending file in the local video folder
        """
        return self._timelapse_folder / self.PENDING

    def _read_pending(self) -> set[date]:
        """
        dates waiting for another attempt
        :param self: this
        :return: parsed dates
        """
        path = self._pending_path()
        if not path.is_file():
            return set()
        found = set()
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                found.add(date.fromisoformat(line.strip()))
            except ValueError:
                continue
        return found

    def _note_pending(self, day: date, waiting: bool):
        """
        remember or forget one day
        :param self: this
        :param day: the calendar day
        :param waiting: True when the share could not be read
        """
        pending = self._read_pending()
        if waiting:
            pending.add(day)
        else:
            pending.discard(day)
        path = self._pending_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            body = "".join(f"{item.isoformat()}\n" for item in sorted(pending))
            path.write_text(body, encoding="utf-8")
        except OSError:
            self.logger.exception("failed to record pending timelapse %s", day.isoformat())

    def _images(self, day: date) -> list[Path]:
        """
        local stills for one day
        :param self: this
        :param day: the calendar day
        :return: matching files
        """
        if not self._camera_folder.is_dir():
            return []
        stamp = day.strftime("%Y-%m-%d")
        return sorted(self._camera_folder.glob(f"{stamp}*{self._extension}"))

    def _video(self, day: date) -> Path:
        """
        local video path for one day
        :param self: this
        :param day: the calendar day
        :return: the path, which may not exist yet
        """
        return self._timelapse_folder / f"{day.strftime('%Y-%m-%d')}{self._video_ext}"
