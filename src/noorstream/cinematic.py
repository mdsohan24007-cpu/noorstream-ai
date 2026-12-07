"""Cinematic landscape rendering through FFmpeg with Bengali-capable ASS subtitles."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile


class CinematicError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class CinematicConfig:
    width: int = 1920
    height: int = 1080
    fps: int = 30
    min_duration: float = 300
    max_duration: float = 420
    title: str = ""


def _ass_escape(path: Path) -> str:
    # FFmpeg filter paths require escaping punctuation, especially drive/colon and quotes.
    return str(path.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def render(visuals: list[str | Path], narration: str | Path, subtitles: str | Path,
           output: str | Path, *, duration: float, music: str | Path | None = None,
           config: CinematicConfig = CinematicConfig(), ffmpeg: str = "ffmpeg") -> Path:
    """Render supplied lawful visuals and narration; subtitles must be SRT/ASS.

    Enforces 1920x1080/30 and 5–7-minute duration defaults. Music is optional;
    a missing/unreadable music path is ignored rather than blocking narration.
    """
    if not config.min_duration <= duration <= config.max_duration:
        raise CinematicError(f"Duration must be {config.min_duration:g}-{config.max_duration:g} seconds")
    paths = [Path(p) for p in visuals]
    if not paths or any(not p.is_file() for p in paths):
        raise CinematicError("Provide at least one existing visual asset")
    voice, subs, target = Path(narration), Path(subtitles), Path(output)
    if not voice.is_file() or not subs.is_file():
        raise CinematicError("Narration audio and supplied subtitle file must both exist")
    binary = shutil.which(ffmpeg)
    if not binary:
        raise CinematicError("FFmpeg is required")
    target.parent.mkdir(parents=True, exist_ok=True)
    args = [binary, "-y"]
    per_visual = duration / len(paths)
    for index, path in enumerate(paths):
        segment_duration = duration - per_visual * index if index == len(paths) - 1 else per_visual
        args += ["-loop", "1", "-t", str(segment_duration), "-i", str(path)]
    args += ["-i", str(voice)]
    use_music = bool(music and Path(music).is_file())
    if use_music:
        args += ["-stream_loop", "-1", "-i", str(music)]
    n = len(paths)
    filters = []
    for i in range(n):
        filters.append(f"[{i}:v]scale={config.width}:{config.height}:force_original_aspect_ratio=increase,crop={config.width}:{config.height},setsar=1,fps={config.fps},format=yuv420p[v{i}]")
    if n == 1:
        filters.append("[v0]null[base]")
    else:
        labels = "".join(f"[v{i}]" for i in range(n))
        filters.append(f"{labels}concat=n={n}:v=1:a=0[base]")
    # Draw emerald/black/gold brand bars; ASS/libass handles Bengali glyph shaping.
    ass = _ass_escape(subs)
    overlay = f"drawbox=x=0:y=0:w=iw:h=10:color=0x087A55:t=fill,drawbox=x=0:y=ih-12:w=iw:h=12:color=0xC9A227:t=fill,drawbox=x=0:y=10:w=iw:h=ih-22:color=0x000000@0.08:t=fill,subtitles='{ass}'"
    title_temp = tempfile.TemporaryDirectory(prefix="noor-cinematic-") if config.title else None
    if config.title:
        title_ass = Path(title_temp.name) / "title.ass"
        title_text = config.title.replace("\\", r"\N").replace("{", r"\{").replace("}", r"\}")
        title_ass.write_text(
            "[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            "Style: Brand,Noto Sans Bengali,48,&H00FFFFFF,&H00FFFFFF,&H00121A15,&H99000000,-1,0,0,0,100,100,0,0,1,3,1,8,80,80,40,1\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            f"Dialogue: 0,0:00:00.00,0:07:00.00,Brand,,0,0,0,,{title_text}\n", encoding="utf-8")
        overlay += f",subtitles='{_ass_escape(title_ass)}'"
    filters.append(f"[base]{overlay}[vout]")
    audio_idx = n + (1 if use_music else 0)
    if use_music:
        filters.append(f"[{audio_idx}:a]volume=1.0[voice];[{audio_idx+1}:a]volume=0.10[music];[voice][music]amix=inputs=2:duration=first:dropout_transition=2[aout]")
    audio_map = "[aout]" if use_music else f"{audio_idx}:a"
    args += ["-filter_complex", ";".join(filters), "-map", "[vout]", "-map", audio_map,
             "-t", str(duration), "-r", str(config.fps), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(target)]
    try:
        result = subprocess.run(args, capture_output=True, text=True, check=False)
    finally:
        if title_temp:
            title_temp.cleanup()
    if result.returncode or not target.is_file():
        target.unlink(missing_ok=True)
        raise CinematicError(f"FFmpeg render failed: {(result.stderr or '').strip()}")
    return target
