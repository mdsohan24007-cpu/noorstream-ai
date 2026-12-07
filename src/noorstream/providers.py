"""Configurable OpenAI-compatible provider failover; credentials are never logged."""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
import random
import time
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


@dataclass(frozen=True, slots=True)
class Provider:
    name: str
    base_url: str
    model: str
    key_envs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ProviderResult:
    provider: str
    model: str
    text: str


class ProviderError(RuntimeError):
    pass


class ProviderManager:
    """Try configured providers/keys once per request; failed keys cool down in memory."""
    def __init__(self, providers: tuple[Provider, ...], *, timeout: float = 45,
                 request_fn: Callable[[str, str, str, str, float], str] | None = None,
                 sleep_fn: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic):
        self.providers = providers
        self.timeout = timeout
        self._request = request_fn or self._http_request
        self._sleep = sleep_fn
        self._clock = clock
        self._cooldown_until: dict[tuple[str, str], float] = {}
        self._cursor: dict[str, int] = {}

    @classmethod
    def from_env(cls) -> "ProviderManager":
        """Load non-secret provider registry JSON; actual key values are resolved per attempt."""
        raw = os.getenv("AI_PROVIDERS_JSON", "[]")
        try:
            records = json.loads(raw)
            providers = tuple(Provider(
                name=str(item["name"]), base_url=str(item["base_url"]).rstrip("/"),
                model=str(item["model"]), key_envs=tuple(item["key_envs"]),
            ) for item in records if item.get("enabled", True))
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError("AI_PROVIDERS_JSON is invalid; see docs/configuration.md") from exc
        return cls(providers)

    @staticmethod
    def _http_request(base_url: str, model: str, key: str, prompt: str, timeout: float) -> str:
        endpoint = base_url if base_url.endswith("/chat/completions") else base_url + "/chat/completions"
        body = json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}],
                           "temperature": 0.4}).encode()
        request = Request(endpoint, data=body, headers={"Authorization": f"Bearer {key}",
                         "Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read())
        return data["choices"][0]["message"]["content"]

    def complete(self, prompt: str, *, max_retries: int = 2, base_backoff: float = 1.0) -> ProviderResult:
        attempts: list[tuple[Provider, str]] = []
        now = self._clock()
        for provider in self.providers:
            configured = [name for name in provider.key_envs if os.getenv(name, "").strip()]
            if not configured:
                continue
            start = self._cursor.get(provider.name, 0) % len(configured)
            ordered = configured[start:] + configured[:start]
            self._cursor[provider.name] = (start + 1) % len(configured)
            attempts.extend((provider, name) for name in ordered)
        attempts = [(p, k) for p, k in attempts if self._cooldown_until.get((p.name, k), 0) <= now]
        if not attempts:
            raise ProviderError("No configured, healthy AI provider keys are available")
        failures: list[str] = []
        for provider, env_name in attempts:
            key = os.environ[env_name]
            for retry in range(max_retries + 1):
                try:
                    text = self._request(provider.base_url, provider.model, key, prompt, self.timeout)
                    return ProviderResult(provider.name, provider.model, text)
                except HTTPError as exc:
                    code = exc.code
                    # Avoid retaining or reporting provider response bodies, which may contain prompt data.
                    if code == 429:
                        self._cooldown_until[(provider.name, env_name)] = self._clock() + 60
                        failures.append(f"{provider.name}/{env_name}: rate limited")
                        break
                    if code in (401, 403):
                        self._cooldown_until[(provider.name, env_name)] = self._clock() + 300
                        failures.append(f"{provider.name}/{env_name}: authorization rejected")
                        break
                    if code >= 500 and retry < max_retries:
                        self._sleep(base_backoff * (2 ** retry) + random.random() * 0.1)
                        continue
                    failures.append(f"{provider.name}/{env_name}: HTTP {code}")
                    break
                except Exception as exc:  # Provider/network boundary: redact text and fail over.
                    if retry < max_retries:
                        self._sleep(base_backoff * (2 ** retry) + random.random() * 0.1)
                        continue
                    self._cooldown_until[(provider.name, env_name)] = self._clock() + 30
                    failures.append(f"{provider.name}/{env_name}: temporary provider failure ({type(exc).__name__})")
                    break
        raise ProviderError("All provider attempts failed: " + "; ".join(failures))
