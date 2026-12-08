import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from noorstream.subtitles import (BengaliSubtitleAligner, SubtitleError, TimedWord,
                                  word_error_rate, words_to_srt)
from noorstream.pipeline import _locate_phrase, ProductionError


class FakeModel:
    def __init__(self, language="bn", transcript_words=("বাংলা", "বই", "পড়ুন")):
        self.language = language
        self.transcript_words = transcript_words

    def transcribe(self, audio, **kwargs):
        self.kwargs = kwargs
        words = [SimpleNamespace(word=w, start=i * .4, end=i * .4 + .3)
                 for i, w in enumerate(self.transcript_words)]
        return [SimpleNamespace(words=words)], SimpleNamespace(language=self.language)


class SubtitleTests(unittest.TestCase):
    def test_word_timestamps_group_into_valid_srt(self):
        output = words_to_srt([TimedWord("বাংলা", 0.0, .4), TimedWord("বই", .45, .8),
                               TimedWord("পড়ুন।", .9, 1.3)], max_words=2)
        self.assertIn("00:00:00,000 --> 00:00:00,800\nবাংলা বই", output)
        self.assertIn("00:00:00,900 --> 00:00:01,300\nপড়ুন।", output)
        self.assertEqual(word_error_rate("কুরআন পড়ুন", "কুরআন পড়ুন।"), 0.0)

    def test_local_aligner_accepts_bengali_and_passes_word_timestamps(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); (root / "model").mkdir(); audio = root / "voice.wav"; audio.write_bytes(b"audio")
            model = FakeModel(); out = root / "captions.srt"
            aligner = BengaliSubtitleAligner(model_path=root / "model", model_factory=lambda _: model)
            self.assertEqual(aligner.align(audio, "বাংলা বই পড়ুন", out), out)
            self.assertTrue(out.read_text(encoding="utf-8").startswith("1\n"))
            self.assertTrue(model.kwargs["word_timestamps"])
            self.assertEqual(model.kwargs["language"], "bn")

    def test_mismatch_language_and_missing_local_model_fail_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); (root / "model").mkdir(); audio = root / "voice.wav"; audio.write_bytes(b"audio")
            with self.assertRaisesRegex(SubtitleError, "differs"):
                BengaliSubtitleAligner(model_path=root / "model", model_factory=lambda _: FakeModel(
                    transcript_words=("ভিন্ন", "কথা"))).align(audio, "বাংলা বই পড়ুন", root / "out.srt")
            with self.assertRaisesRegex(SubtitleError, "Bengali"):
                BengaliSubtitleAligner(model_path=root / "model", model_factory=lambda _: FakeModel(language="en")).align(
                    audio, "বাংলা বই পড়ুন", root / "out.srt")
            with self.assertRaisesRegex(SubtitleError, "pre-downloaded"):
                BengaliSubtitleAligner(model_path=root / "missing").align(audio, "বাংলা", root / "out.srt")

    def test_qa_phrase_approximate_alignment_skips_intro_and_labels(self):
        words = [TimedWord(text, i, i + .3) for i, text in enumerate(
            ("আজকের", "আলোচনা", "প্রশ্ন", "কেন", "নামাজ", "পড়ি?", "উত্তর", "আল্লাহর", "আদেশ।"))]
        left, right = _locate_phrase(words, "কেন নামাজ পড়ি? আল্লাহর আদেশ।", 0)
        self.assertEqual((left, right), (3, 9))
        with self.assertRaises(ProductionError):
            _locate_phrase(words, "সম্পূর্ণ ভিন্ন প্রশ্ন উত্তর", 0)


if __name__ == "__main__": unittest.main()
