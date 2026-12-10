import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from svc.CameraSvc import CameraSvc


class CameraPublishTest(unittest.TestCase):

    def tearDown(self):
        CameraSvc.inst = None
        CameraSvc.inited = False

    def test_process_publishes_the_still_and_does_not_write_current(self):
        root = Path(tempfile.mkdtemp(prefix="ww-cam-"))
        self.addCleanup(shutil.rmtree, root, True)
        image = root / "2026-12-09-14-07-24.jpg"
        image.write_bytes(b"jpeg")
        current = root / "current.jpg"
        CameraSvc.inst = None
        CameraSvc.inited = False
        svc = CameraSvc.__new__(CameraSvc)
        svc.logger = MagicMock()
        svc.camera = MagicMock()
        svc.camera.process.return_value = str(image)
        svc.tslSensorReader = MagicMock()
        svc.tslSensorReader.get_lux.return_value = 12.5
        svc._repo = MagicMock()
        svc._repo.find_latest.return_value = None
        svc._camera_config = MagicMock()
        svc._camera_config.current_file = current
        with patch.object(svc, "add_custom_exif"), patch("svc.CameraSvc.time.sleep"), patch(
            "svc.CameraSvc.MediaCopy"
        ) as media:
            svc.process()
        media.return_value.publish_still.assert_called_once_with(image)
        self.assertFalse(current.exists())
        self.assertTrue(image.is_file())
