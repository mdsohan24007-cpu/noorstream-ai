"""Bengali narration synthesis adapters.

Contract: input text is preserved verbatim; output is an audio file. The default
voice is Bengali (Bangladesh), male-first. No adapter substitutes another language.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess


class VoiceError(RuntimeError):
    """Speech synthesis failed or the requested Bengali voice is unavailable."""


DEFAULT_VOICE = "bn-BD-PradeepNeural"


@dataclass(frozen=True, slots=True)
class VoiceConfig:
    voice: str = DEFAULT_VOICE
    rate: str = "+0%"
    backend: str = "edge-tts"


def synthesize(text: str, output: str | Path, *, config: VoiceConfig = VoiceConfig(),
               executable: str | None = None) -> Path:
    """Synthesize Bengali text. Requires ``edge-tts`` or Bengali-capable eSpeak NG.

    Edge TTS is optional and is called only when explicitly selected (the default).
    The fallback is explicit via backend='espeak'; it is used only if the local
    eSpeak voice inventory advertises Bengali (bn), otherwise a VoiceError results.
    """
    if not isinstance(text, str) or not text.strip():
        raise VoiceError("Narration text must be a non-empty string")
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    if config.backend == "edge-tts":
        binary = executable or shutil.which("edge-tts")
        if not binary:
            raise VoiceError("edge-tts is not installed; install the optional edge-tts package")
        cmd = [binary, "--voice", config.voice, "--rate", config.rate,
               "--text", text, "--write-media", str(target)]
    elif config.backend == "espeak":
        binary = executable or shutil.which("espeak-ng") or shutil.which("espeak")
        if not binary:
            raise VoiceError("Offline Bengali synthesis requires espeak-ng/espeak")
        inventory = subprocess.run([binary, "--voices=bn"], capture_output=True, text=True, check=False)
        if inventory.returncode or not any("bn" in row.split() for row in inventory.stdout.splitlines()[1:]):
            raise VoiceError("No Bengali voice is installed in eSpeak; refusing to synthesize with another language")
        cmd = [binary, "-v", "bn", "-w", str(target), text]
    else:
        raise VoiceError(f"Unsupported voice backend: {config.backend}")
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode or not target.is_file() or target.stat().st_size == 0:
        target.unlink(missing_ok=True)
        detail = result.stderr.strip() if result.stderr else "no audio output was created"
        raise VoiceError(f"Bengali voice synthesis failed: {detail}")
    return target
