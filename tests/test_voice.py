import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from noorstream.voice import VoiceConfig, VoiceError, synthesize


class VoiceTests(unittest.TestCase):
    @patch("noorstream.voice.shutil.which", return_value="/bin/edge-tts")
    @patch("noorstream.voice.subprocess.run")
    def test_edge_tts_bengali_default_and_output(self, run, _which):
        with TemporaryDirectory() as d:
            out = Path(d) / "out.mp3"
            def invoke(args, **kwargs):
                out.write_bytes(b"audio")
                return subprocess.CompletedProcess(args, 0, "", "")
            run.side_effect = invoke
            self.assertEqual(synthesize("বাংলা কথা", out), out)
            args = run.call_args.args[0]
            self.assertIn("bn-BD-PradeepNeural", args)
            self.assertIn("বাংলা কথা", args)

    @patch("noorstream.voice.shutil.which", return_value="/bin/espeak-ng")
    @patch("noorstream.voice.subprocess.run")
    def test_offline_refuses_absent_bengali(self, run, _which):
        run.return_value = subprocess.CompletedProcess([], 0, "Pty Language Age/Gender VoiceName\nen en-us  M  English", "")
        with TemporaryDirectory() as d, self.assertRaisesRegex(VoiceError, "No Bengali voice"):
            synthesize("বাংলা", Path(d) / "out.wav", config=VoiceConfig(backend="espeak"))

    def test_empty_input_rejected(self):
        with self.assertRaises(VoiceError):
            synthesize("  ", "x.mp3")
