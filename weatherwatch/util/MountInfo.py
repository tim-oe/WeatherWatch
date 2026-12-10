import re

__all__ = ["NFS_TYPES", "mount_fstype"]

NFS_TYPES = ("nfs", "nfs4")

_MOUNT_ESCAPE = re.compile(r"\\([0-7]{3})")


def _unescape_mount(value: str) -> str:
    """
    undo octal escapes used in /proc/self/mountinfo paths
    :param value: the raw mount field
    :return: the unescaped path
    """
    return _MOUNT_ESCAPE.sub(lambda match: chr(int(match.group(1), 8)), value)


def _mount_covers(mountpoint: str, resolved: str) -> bool:
    """
    whether resolved sits on mountpoint
    :param mountpoint: the mount point
    :param resolved: the absolute path being checked
    :return: True when resolved is the mount or a child of it
    """
    if mountpoint == "/":
        return resolved.startswith("/")
    prefix = mountpoint.rstrip("/")
    return resolved == prefix or resolved.startswith(prefix + "/")


def mount_fstype(resolved: str, mountinfo: str) -> str | None:
    """
    longest mount-point prefix of resolved, read from mountinfo text
    :param resolved: absolute path
    :param mountinfo: contents of /proc/self/mountinfo
    :return: fstype, or None when no mount covers the path
    """
    best_len = -1
    best_fs = None
    for line in mountinfo.splitlines():
        parts = line.split()
        if "-" not in parts:
            continue
        separator = parts.index("-")
        if separator < 5 or separator + 1 >= len(parts):
            continue
        mountpoint = _unescape_mount(parts[4])
        fstype = parts[separator + 1]
        if _mount_covers(mountpoint, resolved) and len(mountpoint) > best_len:
            best_len = len(mountpoint)
            best_fs = fstype
    return best_fs
