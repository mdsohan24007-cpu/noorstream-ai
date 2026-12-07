import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from noorstream.cinematic import CinematicError, render


class CinematicTests(unittest.TestCase):
    @patch("noorstream.cinematic.shutil.which", return_value="/usr/bin/ffmpeg")
    @patch("noorstream.cinematic.subprocess.run")
    def test_render_dimensions_ass_and_missing_music(self, run, _which):
        with TemporaryDirectory() as d:
            d = Path(d)
            for name in ("visual.png", "narration.mp3", "captions.srt"):
                (d/name).write_bytes(b"x")
            out = d/"out.mp4"
            def invoke(args, **kwargs):
                out.write_bytes(b"render")
                return subprocess.CompletedProcess(args, 0, "", "")
            run.side_effect = invoke
            render([d/"visual.png"], d/"narration.mp3", d/"captions.srt", out,
                   duration=360, music=d/"not-there.mp3")
            cmd = run.call_args.args[0]
            self.assertIn("1920:1080", " ".join(cmd))
            self.assertIn("30", cmd)
            self.assertIn("subtitles=", " ".join(cmd))
            self.assertEqual(cmd.count("-i"), 2)
            self.assertEqual(cmd[cmd.index("-map") + 3], "1:a")

    @patch("noorstream.cinematic.shutil.which", return_value="/usr/bin/ffmpeg")
    @patch("noorstream.cinematic.subprocess.run")
    def test_multiple_visuals_share_timeline_and_audio_input_is_mapped_directly(self, run, _which):
        with TemporaryDirectory() as d:
            d = Path(d)
            for name in ("one.png", "two.png", "voice.wav", "captions.srt"):
                (d/name).write_bytes(b"x")
            out = d/"out.mp4"
            def invoke(args, **kwargs):
                out.write_bytes(b"render")
                return subprocess.CompletedProcess(args, 0, "", "")
            run.side_effect = invoke
            render([d/"one.png", d/"two.png"], d/"voice.wav", d/"captions.srt", out,
                   duration=360)
            cmd = run.call_args.args[0]
            inputs = [cmd[i+1] for i, value in enumerate(cmd[:-1]) if value == "-i"]
            self.assertEqual(len(inputs), 3)
            self.assertEqual(cmd[cmd.index("-map") + 3], "2:a")
            times = [cmd[i+1] for i, value in enumerate(cmd[:-1]) if value == "-t"]
            self.assertEqual(times[:2], ["180.0", "180.0"])

    def test_duration_and_missing_assets_rejected(self):
        with self.assertRaises(CinematicError):
            render([], "missing", "missing", "out", duration=299)
