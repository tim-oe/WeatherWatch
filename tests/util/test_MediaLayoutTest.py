import unittest

from util.MediaLayout import file_date, picture_dir, video_dir


class MediaLayoutTest(unittest.TestCase):

    def test_year_comes_from_the_file_name(self):
        self.assertEqual("pix/2026", picture_dir("2026-12-31-23-59-59.jpg"))
        self.assertEqual("pix/2026", picture_dir("2026-01-01-00-00-00.jpg"))
        self.assertEqual("vid/2025", video_dir("2025-12-31.mp4"))
        self.assertEqual("vid/2026", video_dir("2026-01-01.mp4"))

    def test_december_stays_in_its_year(self):
        self.assertEqual(file_date("2026-12-09-14-07-24.jpg").isoformat(), "2026-12-09")
        self.assertEqual(picture_dir("2026-12-09-14-07-24.jpg"), "pix/2026")

    def test_malformed_names_are_rejected(self):
        for name in ("current.jpg", "notes.txt", "2026-13-01.jpg", "2026-02-30.jpg", ""):
            self.assertIsNone(file_date(name), name)
            self.assertIsNone(picture_dir(name), name)
            self.assertIsNone(video_dir(name), name)
