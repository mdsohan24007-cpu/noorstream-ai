"""Media probing and deterministic output quality gates using FFmpeg's ffprobe."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import shutil
import subprocess


class MediaError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class MediaInfo:
    path: Path
    width: int
    height: int
    duration: float
    fps: float
    has_audio: bool
    video_codec: str
    audio_codec: str | None


def probe(path: Path | str, *, ffprobe: str = "ffprobe") -> MediaInfo:
    media_path = Path(path)
    if not media_path.is_file():
        raise MediaError(f"Media file does not exist: {media_path}")
    binary = shutil.which(ffprobe)
    if not binary:
        raise MediaError("ffprobe is required; install FFmpeg and ensure ffprobe is on PATH")
    result = subprocess.run([binary, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(media_path)],
                            check=False, capture_output=True, text=True)
    if result.returncode:
        raise MediaError("ffprobe could not read the media file")
    try:
        data = json.loads(result.stdout)
        streams = data["streams"]
        video = next(stream for stream in streams if stream.get("codec_type") == "video")
        audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
        duration = float(data.get("format", {}).get("duration") or video.get("duration"))
        rate = video.get("avg_frame_rate", "0/1").split("/")
        fps = float(rate[0]) / float(rate[1]) if float(rate[1]) else 0.0
        return MediaInfo(media_path, int(video["width"]), int(video["height"]), duration, fps,
                         audio is not None, video.get("codec_name", "unknown"),
                         audio.get("codec_name") if audio else None)
    except (KeyError, StopIteration, TypeError, ValueError, ZeroDivisionError) as exc:
        raise MediaError("ffprobe returned incomplete or invalid stream metadata") from exc


def validate_long(info: MediaInfo) -> None:
    errors = []
    if (info.width, info.height) != (1920, 1080):
        errors.append(f"long video must be 1920x1080 (got {info.width}x{info.height})")
    if not 5 * 60 <= info.duration <= 7 * 60:
        errors.append(f"long video must be 5-7 minutes (got {info.duration:.1f}s)")
    if not 29.5 <= info.fps <= 30.5:
        errors.append(f"long video must be 30 FPS (got {info.fps:.2f})")
    if not info.has_audio:
        errors.append("video must contain an audio track")
    if errors:
        raise MediaError("; ".join(errors))


def validate_short(info: MediaInfo, *, min_seconds: float = 1, max_seconds: float = 180) -> None:
    errors = []
    if (info.width, info.height) != (1080, 1920):
        errors.append(f"Short must be 1080x1920 (got {info.width}x{info.height})")
    if not min_seconds <= info.duration <= max_seconds:
        errors.append(f"Short duration must be {min_seconds:g}-{max_seconds:g}s (got {info.duration:.1f}s)")
    if not info.has_audio:
        errors.append("Short must contain an audio track")
    if errors:
        raise MediaError("; ".join(errors))


def audio_duration(path: Path | str, *, ffprobe: str = "ffprobe") -> float:
    """Return audio/container duration in seconds using FFprobe, without assuming a codec."""
    media_path = Path(path)
    if not media_path.is_file():
        raise MediaError(f"Media file does not exist: {media_path}")
    binary = shutil.which(ffprobe)
    if not binary:
        raise MediaError("ffprobe is required; install FFmpeg and ensure ffprobe is on PATH")
    result = subprocess.run([binary, "-v", "error", "-show_entries", "format=duration",
                             "-of", "default=noprint_wrappers=1:nokey=1", str(media_path)],
                            check=False, capture_output=True, text=True)
    try:
        duration = float(result.stdout.strip()) if result.returncode == 0 else 0.0
    except ValueError:
        duration = 0.0
    if duration <= 0:
        raise MediaError("ffprobe could not determine a positive audio duration")
    return duration
