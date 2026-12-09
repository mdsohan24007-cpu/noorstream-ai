import math
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
import wave

from noorstream.cinematic import CinematicConfig, render
from noorstream.media import probe, validate_short
from noorstream.shorts import QASegment, create as create_short

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


@unittest.skipUnless(FFMPEG and FFPROBE, "FFmpeg and FFprobe are required for media integration tests")
class MediaIntegrationTests(unittest.TestCase):
    def test_real_landscape_and_vertical_encodes_have_expected_streams_and_geometry(self):
        filters = subprocess.run([FFMPEG, "-hide_banner", "-filters"],
                                 capture_output=True, text=True, check=False)
        if "subtitles" not in (filters.stdout + filters.stderr):
            self.skipTest("FFmpeg build does not include the subtitles/libass filter")

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            image = root / "emerald.ppm"
            image.write_bytes(b"P6\n96 54\n255\n" + bytes((4, 72, 52)) * (96 * 54))
            narration = root / "voice.wav"
            sample_rate = 16000
            samples = [int(7000 * math.sin(2 * math.pi * 440 * index / sample_rate))
                       for index in range(sample_rate * 2)]
            with wave.open(str(narration), "wb") as audio:
                audio.setnchannels(1)
                audio.setsampwidth(2)
                audio.setframerate(sample_rate)
                audio.writeframes(b"".join(struct.pack("<h", sample) for sample in samples))

            subtitles = root / "captions.srt"
            subtitles.write_text("1\n00:00:00,000 --> 00:00:01,800\nবাংলা পরীক্ষা\n", encoding="utf-8")
            landscape = root / "landscape.mp4"
            render([image], narration, subtitles, landscape, duration=2,
                   config=CinematicConfig(min_duration=1, max_duration=3, title=""))
            landscape_info = probe(landscape)
            self.assertEqual((landscape_info.width, landscape_info.height), (1920, 1080))
            self.assertTrue(landscape_info.has_audio)
            self.assertGreaterEqual(landscape_info.duration, 1.8)
            self.assertLessEqual(landscape_info.duration, 2.5)

            segment = QASegment(0, 2, "প্রশ্ন?", "উত্তর।", "প্রশ্ন", "উত্তরের বিবরণ", "সূত্র")
            short_path = root / "short.mp4"
            create_short(landscape, segment, subtitles, short_path)
            short_info = probe(short_path)
            validate_short(short_info, min_seconds=1, max_seconds=90)
            self.assertEqual((short_info.width, short_info.height), (1080, 1920))
            self.assertTrue(short_info.has_audio)
            self.assertGreaterEqual(short_info.duration, 1.8)
            self.assertLessEqual(short_info.duration, 2.5)


if __name__ == "__main__":
    unittest.main()
