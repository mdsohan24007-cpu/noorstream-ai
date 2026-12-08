"""Environment configuration. Secrets are never loaded into printable settings."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc


@dataclass(frozen=True, slots=True)
class Settings:
    daily_long_video_target: int = 3
    shorts_per_long: int = 2
    state_db: Path = Path("state/noorstream.sqlite3")
    output_dir: Path = Path("output")
    publishing_enabled: bool = False
    publishing_authorized: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        settings = cls(
            daily_long_video_target=_int("DAILY_LONG_VIDEO_TARGET", 3),
            shorts_per_long=_int("SHORTS_PER_LONG", 2),
            state_db=Path(os.getenv("STATE_DB", "state/noorstream.sqlite3")),
            output_dir=Path(os.getenv("OUTPUT_DIR", "output")),
            publishing_enabled=_bool("PUBLISHING_ENABLED"),
            publishing_authorized=_bool("PUBLISHING_AUTHORIZED"),
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        if not 3 <= self.daily_long_video_target <= 5:
            raise ValueError("DAILY_LONG_VIDEO_TARGET must be between 3 and 5")
        if self.shorts_per_long < 0:
            raise ValueError("SHORTS_PER_LONG cannot be negative")
        if self.publishing_enabled and not self.publishing_authorized:
            raise ValueError("Publishing cannot be enabled until publishing authorization is explicitly confirmed")


def require_secret(name: str) -> str:
    """Resolve a secret at point of use; do not log or serialize the return value."""
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Required credential is not configured: {name}")
    return value
