"""FFmpeg audio normalization/mixing for clear Bengali narration."""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess


class AudioError(RuntimeError):
    pass


def normalize_voice(source: str | Path, output: str | Path, *, ffmpeg: str = "ffmpeg") -> Path:
    """Normalize narration to a broadcast-style loudness target and stereo 48 kHz."""
    source, target = Path(source), Path(output)
    if not source.is_file():
        raise AudioError("Narration source audio does not exist")
    binary = shutil.which(ffmpeg)
    if not binary:
        raise AudioError("FFmpeg is required for audio normalization")
    target.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run([binary, "-y", "-i", str(source), "-af",
        "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(target)],
        capture_output=True, text=True, check=False)
    if result.returncode or not target.is_file() or target.stat().st_size == 0:
        target.unlink(missing_ok=True)
        raise AudioError(f"Narration normalization failed ({result.returncode})")
    return target


def mix_narration_music(voice: str | Path, music: str | Path | None, output: str | Path, *,
                        duration: float | None = None, ffmpeg: str = "ffmpeg") -> Path:
    """Keep voice foregrounded; absent music is a valid voice-only output."""
    voice, target = Path(voice), Path(output)
    if not voice.is_file():
        raise AudioError("Narration source audio does not exist")
    binary = shutil.which(ffmpeg)
    if not binary:
        raise AudioError("FFmpeg is required for audio mixing")
    target.parent.mkdir(parents=True, exist_ok=True)
    has_music = bool(music and Path(music).is_file())
    if has_music:
        args = [binary, "-y", "-i", str(voice), "-stream_loop", "-1", "-i", str(music),
                "-filter_complex", "[0:a]loudnorm=I=-16:TP=-1.5:LRA=11[voice];"
                "[1:a]volume=0.08[music];[music][voice]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[duck];"
                "[voice][duck]amix=inputs=2:duration=first:dropout_transition=2[a]",
                "-map", "[a]", "-ar", "48000", "-ac", "2", "-c:a", "aac"]
    else:
        args = [binary, "-y", "-i", str(voice), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                "-ar", "48000", "-ac", "2", "-c:a", "aac"]
    if duration is not None:
        if duration <= 0:
            raise ValueError("duration must be positive")
        args += ["-t", str(duration)]
    args.append(str(target))
    result = subprocess.run(args, capture_output=True, text=True, check=False)
    if result.returncode or not target.is_file() or target.stat().st_size == 0:
        target.unlink(missing_ok=True)
        raise AudioError(f"Audio mix failed ({result.returncode})")
    return target
