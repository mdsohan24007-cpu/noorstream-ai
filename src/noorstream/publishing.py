"""Shared fail-closed publishing contracts and isolated multi-provider attempts."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping, Protocol


class PublishingBlocked(PermissionError):
    """Publishing is disabled or lacks explicit owner authorization."""


class PublishError(RuntimeError):
    """Redacted provider publishing failure."""


@dataclass(frozen=True, slots=True)
class PublishResult:
    provider: str
    remote_id: str
    url: str | None = None
    already_published: bool = False


@dataclass(frozen=True, slots=True)
class ProviderAttempt:
    provider: str
    result: PublishResult | None = None
    error: str | None = None


class IdempotencyStore(Protocol):
    def get(self, provider: str, dedupe_id: str) -> PublishResult | None: ...
    def put(self, provider: str, dedupe_id: str, result: PublishResult) -> None: ...


def require_publishing(enabled: bool = False, owner_authorized: bool = False) -> None:
    """Guard must be called before resolving credentials, clients, or network transports."""
    if enabled is not True or owner_authorized is not True:
        raise PublishingBlocked("Publishing requires both feature enablement and explicit owner authorization")


def attempt_independently(operations: Mapping[str, Callable[[], PublishResult]]) -> dict[str, ProviderAttempt]:
    """Run every provider even if a preceding provider raises; omit sensitive exception text."""
    attempts: dict[str, ProviderAttempt] = {}
    for name, operation in operations.items():
        try:
            attempts[name] = ProviderAttempt(name, result=operation())
        except Exception as exc:
            attempts[name] = ProviderAttempt(name, error=f"{type(exc).__name__}: provider attempt failed")
    return attempts
