import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from timelapse import launch


class TimelapseLaunchTest(unittest.TestCase):

    def test_launch_passes_the_date_and_folders(self):
        with patch("timelapse.Timelapse") as timelapse:
            launch(["timelapse.py", "2024-10-20", "/tmp/pix", "/tmp/vid"])
        timelapse.return_value.process.assert_called_once_with(date(2024, 10, 20), Path("/tmp/pix"), Path("/tmp/vid"))

    def test_launch_without_arguments_uses_the_defaults(self):
        with patch("timelapse.Timelapse") as timelapse:
            launch(["timelapse.py"])
        timelapse.return_value.process.assert_called_once_with(None, None, None)
