import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from noorstream.thumbnails import ThumbnailError, generate


class ThumbnailTests(unittest.TestCase):
    def test_requires_title_and_subject(self):
        with self.assertRaises(ThumbnailError):
            generate("missing.png", "", "out.jpg")

    @patch("noorstream.thumbnails.shutil.which", return_value="/usr/bin/ffmpeg")
    @patch("noorstream.thumbnails.subprocess.run")
    def test_thumbnail_uses_single_local_subject_and_ass_title(self, run, _which):
        with TemporaryDirectory() as d:
            d = Path(d)
            img, out = d/"person.png", d/"thumb.jpg"
            img.write_bytes(b"image")
            def invoke(args, **kwargs):
                # Verify the temporary ASS file exists while ffmpeg is invoked.
                ass_arg = next(part.split("subtitles='")[1].split("'")[0] for part in args if "subtitles=" in part)
                self.assertTrue(Path(ass_arg.replace(r"\:", ":")).is_file())
                out.write_bytes(b"thumb")
                return subprocess.CompletedProcess(args, 0, "", "")
            run.side_effect = invoke
            generate(img, "বাংলা শিরোনাম", out)
            cmd = run.call_args.args[0]
            self.assertIn("1280:720", " ".join(cmd))
            self.assertEqual(cmd.count("-i"), 1)
