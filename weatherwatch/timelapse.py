#!/usr/bin/env python3.11
# -*- coding: utf-8 -*-
import sys
from datetime import date
from pathlib import Path

from camera.Timelapse import Timelapse


def launch(argv: list[str]):
    """
    build one day's video from the command arguments
    :param argv: program name, then optional date, image folder, and video folder
    """
    requested = date.fromisoformat(argv[1]) if len(argv) > 1 else None
    images = Path(argv[2]) if len(argv) > 2 else None
    videos = Path(argv[3]) if len(argv) > 3 else None
    Timelapse().process(requested, images, videos)


if __name__ == "__main__":
    launch(sys.argv)
