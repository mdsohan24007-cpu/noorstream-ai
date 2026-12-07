"""Create vertical Shorts only from explicitly timed, complete Q&A segments."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess


class ShortsError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class QASegment:
    start: float
    end: float
    question: str
    answer: str
    title: str
    description: str
    original_reference: str

    def validate(self) -> None:
        if self.start < 0 or self.end <= self.start:
            raise ShortsError("Q&A timestamps must have a non-negative start and end after start")
        if not all(x.strip() for x in (self.question, self.answer, self.title, self.description, self.original_reference)):
            raise ShortsError("Complete question, answer, separate title/description, and original reference are required")
        if not self.question.rstrip().endswith(("?", "？")):
            raise ShortsError("Question must be complete and end with a question mark")
        if not self.answer.rstrip().endswith((".", "!", "?", "।", "…")):
            raise ShortsError("Answer must be a complete sentence; truncated Q&A is not allowed")


def create(source: str | Path, segment: QASegment, subtitles: str | Path,
           output: str | Path, *, ffmpeg: str = "ffmpeg") -> Path:
    """Crop the supplied timestamp range to 1080x1920 with blurred landscape fit.

    Caller supplies a subtitle track for the exact complete Q&A; text-safe area is
    enforced via ASS styling (SRT inputs are converted through an ffmpeg filter).
    No clip selection, sentence cutting, publishing, or reference inference occurs.
    """
    segment.validate()
    video, subs, target = Path(source), Path(subtitles), Path(output)
    if not video.is_file() or not subs.is_file():
        raise ShortsError("Source video and subtitle file must exist")
    binary = shutil.which(ffmpeg)
    if not binary:
        raise ShortsError("FFmpeg is required")
    target.parent.mkdir(parents=True, exist_ok=True)
    # Background blurred fill plus foreground fit. Subtitle margin places text clear of UI zones.
    subpath = str(subs.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
    vf = ("split=2[bg][fg];[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=28:12[blur];"
          "[fg]scale=1080:1400:force_original_aspect_ratio=decrease[fit];[blur][fit]overlay=(W-w)/2:(H-h)/2:shortest=1,"
          f"subtitles='{subpath}':force_style='FontName=Noto Sans Bengali,FontSize=46,PrimaryColour=&H00FFFFFF,"
          "OutlineColour=&H00000000,BorderStyle=1,Outline=3,Shadow=1,Alignment=2,MarginV=300,MarginL=90,MarginR=90'")
    args = [binary, "-y", "-ss", str(segment.start), "-i", str(video), "-t", str(segment.end-segment.start),
            "-vf", vf, "-r", "30", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(target)]
    result = subprocess.run(args, capture_output=True, text=True, check=False)
    if result.returncode or not target.is_file():
        target.unlink(missing_ok=True)
        raise ShortsError(f"FFmpeg Short generation failed: {(result.stderr or '').strip()}")
    return target
