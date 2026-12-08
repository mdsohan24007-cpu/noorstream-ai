"""Local-only Bengali thumbnail generation; titles are supplied, never invented."""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess


class ThumbnailError(RuntimeError):
    pass


def generate(subject_image: str | Path, title: str, output: str | Path, *,
             ffmpeg: str = "ffmpeg", font: str | Path | None = None) -> Path:
    """Compose a 1280x720 emerald/gold thumbnail from one chosen local image.

    Uses FFmpeg/libass for Bengali glyph shaping; install a Bengali-capable font
    (e.g. Noto Sans Bengali) and pass its path when not discoverable by fontconfig.
    A title is mandatory and used verbatim; this function makes no factual claims.
    """
    image, target = Path(subject_image), Path(output)
    if not image.is_file():
        raise ThumbnailError("Selected subject image does not exist")
    if not isinstance(title, str) or not title.strip():
        raise ThumbnailError("A non-empty Bengali title must be supplied by the caller")
    binary = shutil.which(ffmpeg)
    if not binary:
        raise ThumbnailError("FFmpeg with libass is required")
    target.parent.mkdir(parents=True, exist_ok=True)
    # drawtext is deliberately avoided: libass provides complex-script shaping.
    import tempfile
    escaped = title.replace("\\", r"\N").replace("{", r"\{").replace("}", r"\}")
    font_name = "Noto Sans Bengali"
    if font:
        fpath = Path(font)
        if not fpath.is_file():
            raise ThumbnailError("Requested Bengali font file does not exist")
        font_name = fpath.stem
    with tempfile.TemporaryDirectory(prefix="noor-thumb-") as tmp:
        assfile = Path(tmp) / "title.ass"
        assfile.write_text(
            "[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\nWrapStyle: 2\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Title,{font_name},62,&H0000FFFFFF,&H0000FFFFFF,&H00121A15,&H99000000,-1,0,0,0,100,100,0,0,1,4,2,2,72,72,55,1\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            f"Dialogue: 0,0:00:00.00,0:00:10.00,Title,,0,0,0,,{escaped}\n", encoding="utf-8")
        ass = str(assfile).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
        vf = ("scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,"
              "drawbox=x=0:y=0:w=iw:h=ih:color=0x001b13@0.35:t=fill,"
              f"drawbox=x=0:y=ih-220:w=iw:h=220:color=0x001b13@0.78:t=fill,subtitles='{ass}'")
        args = [binary, "-y", "-i", str(image), "-vf", vf, "-frames:v", "1", "-q:v", "2", str(target)]
        result = subprocess.run(args, capture_output=True, text=True, check=False)
        if result.returncode or not target.is_file():
            target.unlink(missing_ok=True)
            raise ThumbnailError(f"Thumbnail generation failed: {(result.stderr or '').strip()}")
    return target
