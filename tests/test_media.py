import unittest
from pathlib import Path

from noorstream.media import MediaError, MediaInfo, validate_long, validate_short


class MediaTests(unittest.TestCase):
    def test_valid_long_video_metadata(self):
        validate_long(MediaInfo(Path("x.mp4"), 1920, 1080, 360, 30, True, "h264", "aac"))

    def test_long_rejects_wrong_resolution_and_no_audio(self):
        info = MediaInfo(Path("x.mp4"), 1280, 720, 360, 30, False, "h264", None)
        with self.assertRaises(MediaError):
            validate_long(info)

    def test_valid_short_metadata(self):
        validate_short(MediaInfo(Path("x.mp4"), 1080, 1920, 45, 30, True, "h264", "aac"))

    def test_short_rejects_landscape(self):
        with self.assertRaisesRegex(MediaError, "1080x1920"):
            validate_short(MediaInfo(Path("x.mp4"), 1920, 1080, 45, 30, True, "h264", "aac"))


if __name__ == "__main__":
    unittest.main()
