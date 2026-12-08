"""Local Bengali speech recognition/alignment for word-timed subtitles.

Requires a pre-downloaded faster-whisper model directory. The module never downloads
models, calls a hosted API, or makes subtitles from estimated word durations; it blocks
when the recognized Bengali speech materially differs from the approved script.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any, Callable, Iterable


class SubtitleError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class TimedWord:
    text: str
    start: float
    end: float


@dataclass(frozen=True, slots=True)
class AlignmentResult:
    words: tuple[TimedWord, ...]
    transcript: str
    word_error_rate: float


def _normalize(text: str) -> list[str]:
    return re.findall(r"[\w\u0980-\u09FF]+", text.casefold(), flags=re.UNICODE)


def word_error_rate(expected: str, actual: str) -> float:
    ref, hyp = _normalize(expected), _normalize(actual)
    if not ref:
        return 0.0 if not hyp else 1.0
    row = list(range(len(hyp) + 1))
    for i, word in enumerate(ref, 1):
        new = [i]
        for j, other in enumerate(hyp, 1):
            new.append(min(new[-1] + 1, row[j] + 1, row[j-1] + (word != other)))
        row = new
    return row[-1] / len(ref)


def _timestamp(seconds: float) -> str:
    ms = max(0, round(seconds * 1000))
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def words_to_srt(words: Iterable[TimedWord], *, max_words: int = 7, max_chars: int = 38) -> str:
    if max_words < 1 or max_chars < 8:
        raise ValueError("max_words and max_chars are too small")
    groups: list[list[TimedWord]] = []
    current: list[TimedWord] = []
    length = 0
    for word in words:
        if not word.text.strip() or word.start < 0 or word.end <= word.start:
            raise SubtitleError("Word timestamps must be positive, ordered and non-empty")
        if current and (len(current) >= max_words or length + len(word.text) + 1 > max_chars):
            groups.append(current)
            current, length = [], 0
        current.append(word)
        length += len(word.text) + (1 if len(current) > 1 else 0)
    if current:
        groups.append(current)
    if not groups:
        raise SubtitleError("No aligned Bengali words were returned")
    blocks = []
    for index, group in enumerate(groups, 1):
        blocks.append(f"{index}\n{_timestamp(group[0].start)} --> {_timestamp(group[-1].end)}\n" +
                      " ".join(item.text.strip() for item in group))
    return "\n\n".join(blocks) + "\n"


class BengaliSubtitleAligner:
    def __init__(self, *, model_path: str | Path, model_factory: Callable[..., Any] | None = None,
                 max_word_error_rate: float = 0.15):
        self.model_path = Path(model_path)
        self.model_factory = model_factory
        self.max_word_error_rate = max_word_error_rate

    def transcribe_words(self, audio: str | Path, approved_script_text: str) -> AlignmentResult:
        audio_path = Path(audio)
        if not audio_path.is_file():
            raise SubtitleError("Narration audio does not exist")
        if not self.model_path.is_dir():
            raise SubtitleError("Provide a pre-downloaded faster-whisper model directory; auto-download is disabled")
        if self.model_factory is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError:
                raise SubtitleError("Install the optional asr extra to align Bengali subtitles") from None
            model = WhisperModel(str(self.model_path), device="cpu", compute_type="int8")
        else:
            model = self.model_factory(str(self.model_path))
        try:
            segments, info = model.transcribe(str(audio_path), language="bn", word_timestamps=True,
                                               vad_filter=True, beam_size=5)
            if str(getattr(info, "language", "bn")).lower() not in {"bn", "ben"}:
                raise SubtitleError("Speech recognizer did not identify Bengali; subtitles are held")
            words: list[TimedWord] = []
            recognized = []
            for segment in segments:
                for word in getattr(segment, "words", None) or []:
                    text = str(getattr(word, "word", "")).strip()
                    start, end = float(word.start), float(word.end)
                    if text:
                        words.append(TimedWord(text, start, end))
                        recognized.append(text)
            transcript = " ".join(recognized)
            wer = word_error_rate(approved_script_text, transcript)
            if wer > self.max_word_error_rate:
                raise SubtitleError(f"Recognized speech differs from the approved Bengali script (WER {wer:.1%})")
            words_to_srt(words)
        except SubtitleError:
            raise
        except Exception as exc:
            raise SubtitleError(f"Local Bengali subtitle alignment failed ({type(exc).__name__})") from None
        return AlignmentResult(tuple(words), transcript, wer)

    def align(self, audio: str | Path, approved_script_text: str, output: str | Path) -> Path:
        aligned = self.transcribe_words(audio, approved_script_text)
        content = words_to_srt(aligned.words)
        target = Path(output)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target
