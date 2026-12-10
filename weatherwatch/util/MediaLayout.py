import re
from datetime import date, datetime
from pathlib import Path

__all__ = ["PICTURE_ROOT", "VIDEO_ROOT", "file_date", "picture_dir", "video_dir"]

PICTURE_ROOT = "pix"
VIDEO_ROOT = "vid"

# YYYY-MM-DD or YYYY-MM-DD-HH-MM-SS, optional extension. The year is the name, never mtime.
_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:-\d{2}-\d{2}-\d{2})?(?:\.[^.]+)?$")


def file_date(name: str) -> date | None:
    """
    calendar day encoded in a media file name
    :param name: file name or path
    :return: the date, or None when the name has no YYYY-MM-DD prefix
    """
    match = _NAME.match(Path(name).name)
    if match is None:
        return None
    try:
        return datetime.strptime(match.group(1), "%Y-%m-%d").date()
    except ValueError:
        return None


def picture_dir(name: str) -> str | None:
    """
    NAS directory for a timestamped still, relative to the backup folder
    :param name: file name or path
    :return: pix/YYYY, or None when the name has no date
    """
    stamped = file_date(name)
    if stamped is None:
        return None
    return f"{PICTURE_ROOT}/{stamped.year}"


def video_dir(name: str) -> str | None:
    """
    NAS directory for a timelapse, relative to the backup folder
    :param name: file name or path
    :return: vid/YYYY, or None when the name has no date
    """
    stamped = file_date(name)
    if stamped is None:
        return None
    return f"{VIDEO_ROOT}/{stamped.year}"
