from pathlib import Path

from util.Logger import logger
from util.MediaLayout import picture_dir
from util.NasTarget import NasTarget

__all__ = ["MediaCopy"]


@logger
class MediaCopy:
    """
    copy one finished still onto the NAS without blocking capture on a dead share
    """

    def publish_still(self, image: Path):
        """
        copy one timestamped still into pix/YYYY, creating that year folder when it is missing
        the still is removed only after its own copy succeeds
        :param self: this
        :param image: local timestamped image
        """
        try:
            target = NasTarget()
            if not target.ensure_ready():
                target.note_push(False)
                self.logger.info("keeping %s; nas is not ready", image.name)
                return
            relative = picture_dir(image.name)
            if relative is None:
                self.logger.error("keeping %s; name has no date", image.name)
                return
            if target.send([image], relative, timeout=NasTarget.FILE_TIMEOUT, ready=True):
                target.release([image])
            else:
                self.logger.info("keeping %s until the nas copy succeeds", image.name)
        except Exception:
            self.logger.exception("nas copy failed")
