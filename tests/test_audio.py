import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from noorstream.audio import AudioError, mix_narration_music, normalize_voice


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is not installed")
class AudioTests(unittest.TestCase):
    def test_normalize_and_voice_only_fallback_encode_real_audio(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); source = root / "voice.wav"
            made = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                "sine=frequency=440:duration=0.7", "-c:a", "pcm_s16le", str(source)], capture_output=True)
            self.assertEqual(made.returncode, 0, made.stderr.decode(errors="replace"))
            normalized = normalize_voice(source, root / "normalized.wav")
            self.assertGreater(normalized.stat().st_size, 1000)
            mixed = mix_narration_music(normalized, None, root / "voice-only.m4a")
            self.assertGreater(mixed.stat().st_size, 1000)
            probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,sample_rate",
                "-of", "default=noprint_wrappers=1", str(mixed)], capture_output=True, text=True)
            self.assertEqual(probe.returncode, 0)
            self.assertIn("codec_name=aac", probe.stdout)
            self.assertIn("sample_rate=48000", probe.stdout)

    def test_missing_voice_fails_before_encoding(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(AudioError, "does not exist"):
                normalize_voice(Path(folder) / "missing.wav", Path(folder) / "out.wav")


if __name__ == "__main__": unittest.main()
