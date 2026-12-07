import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from noorstream.shorts import QASegment, ShortsError, create


def segment(**changes):
    values = dict(start=12, end=35, question="কেন এমন হয়?", answer="এর একটি কারণ রয়েছে।",
                  title="উত্তরের শিরোনাম", description="সম্পূর্ণ উত্তর", original_reference="https://example.org/ref")
    values.update(changes)
    return QASegment(**values)


class ShortsTests(unittest.TestCase):
    def test_rejects_cut_off_answer(self):
        with self.assertRaisesRegex(ShortsError, "complete sentence"):
            segment(answer="উত্তর অসম্পূর্ণ") .validate()

    @patch("noorstream.shorts.shutil.which", return_value="/usr/bin/ffmpeg")
    @patch("noorstream.shorts.subprocess.run")
    def test_only_timestamped_segment_and_vertical_blur(self, run, _which):
        with TemporaryDirectory() as d:
            d = Path(d)
            for name in ("source.mp4", "sub.srt"):
                (d/name).write_bytes(b"x")
            out = d/"short.mp4"
            def invoke(args, **kwargs):
                out.write_bytes(b"video")
                return subprocess.CompletedProcess(args, 0, "", "")
            run.side_effect = invoke
            create(d/"source.mp4", segment(), d/"sub.srt", out)
            cmd = run.call_args.args[0]
            self.assertIn("-ss", cmd)
            self.assertIn("12", cmd)
            self.assertIn("1080:1920", " ".join(cmd))
            self.assertIn("boxblur", " ".join(cmd))
