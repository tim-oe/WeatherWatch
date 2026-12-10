import sys
from datetime import datetime, timedelta
from pathlib import Path
from subprocess import PIPE, Popen, TimeoutExpired

from util.Logger import logger

__all__ = ["Rsync"]


@logger
class Rsync:
    """
    simple wrapper around rsync, assumes on path
    would be nice pure python, but this is only supported on a PI
    """

    ON_POSIX = "posix" in sys.builtin_module_names

    BASE_CMD = ["rsync", "-a", "--no-perms", "--no-owner", "--no-group"]

    ARCHIVE_TIMEOUT = 60 * 5

    def archive(self, src: str, dest: str) -> bool:
        """
        archive data
        :param self: this
        :param src: the source folder
        :param dest: the destination folder
        :return: True when rsync exits 0
        """
        self.logger.info("starting rsync %s -> %s", src, dest)

        cmd = list(self.BASE_CMD)
        cmd.append(src)
        cmd.append(dest)
        return self._run(cmd, self.ARCHIVE_TIMEOUT)

    def copy_names(self, directory: Path, names: list[str], dest: Path, timeout: float) -> bool:
        """
        copy named files from one directory into another
        :param self: this
        :param directory: folder that holds the named files
        :param names: file names relative to that folder
        :param dest: destination directory
        :param timeout: seconds before the process is killed
        :return: True when rsync exits 0
        """
        self.logger.info("starting rsync %s file(s) %s -> %s", len(names), directory, dest)
        cmd = list(self.BASE_CMD)
        cmd.extend(["--files-from=-", f"{directory}/", f"{dest}/"])
        return self._run(cmd, timeout, "\n".join(names) + "\n")

    def copy_filtered(self, source: Path, dest: Path, prefix: str, timeout: float) -> bool:
        """
        copy files whose names start with prefix
        :param self: this
        :param source: folder to read
        :param dest: folder to write
        :param prefix: file name prefix
        :param timeout: seconds before the process is killed
        :return: True when rsync exits 0
        """
        self.logger.info("starting rsync %s/%s* -> %s", source, prefix, dest)
        cmd = list(self.BASE_CMD)
        cmd.extend(["--include", f"{prefix}*", "--exclude", "*", f"{source}/", f"{dest}/"])
        return self._run(cmd, timeout)

    def _run(self, cmd: list[str], timeout: float, stdin_text: str | None = None) -> bool:
        """
        run one rsync command and stop it if it does not finish
        :param self: this
        :param cmd: argv
        :param timeout: seconds before the process is killed
        :param stdin_text: optional stdin
        :return: True when rsync exits 0
        """
        with Popen(
            cmd,
            stdin=PIPE if stdin_text is not None else None,
            stderr=PIPE,
            text=True,
            close_fds=Rsync.ON_POSIX,
        ) as process:
            try:
                _, err = process.communicate(stdin_text, timeout=timeout)
            except TimeoutExpired:
                self.logger.error("rsync timed out")
                process.kill()
                process.wait()
                return False

            if process.returncode != 0:
                self.logger.error("rsync failed %s: %s", process.returncode, (err or "").strip())
                return False

            self.logger.info("rsync subprocess complete %s", process.returncode)
            return True

    def purge(self, src: str, days_ago: int):
        """
        purge data older than a given days from current date
        :param self: this
        :param src: the source folder
        :param days_ago: the days to purge data
        """
        cutoff_date = datetime.now() - timedelta(days=days_ago)
        src_dir: Path = Path(src)

        for file in src_dir.iterdir():
            if file.is_file():
                file_stat = file.stat()
                modification_time = datetime.fromtimestamp(file_stat.st_mtime)

                if modification_time < cutoff_date:
                    file.unlink()
