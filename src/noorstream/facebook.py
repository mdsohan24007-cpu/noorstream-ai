"""Facebook Page video and Reels publishing adapters.

Reels use Meta's documented start -> rupload binary transfer -> finish protocol.
These adapters stay disabled unless both an operator feature flag and explicit owner
authorization are set. Resumable Reels upload recovery and Reels scheduling are not
implemented; callers must retry a failed upload as a fresh publish attempt.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from .publishing import IdempotencyStore, PublishError, PublishResult, require_publishing
from .seo import BengaliMetadata, validate_metadata


class FacebookPublisher:
    def __init__(self, *, graph_base_url: str, graph_version: str,
                 page_id: str, token_resolver: Callable[[], str],
                 idempotency_store: IdempotencyStore,
                 http_post: Callable[..., Any] | None = None,
                 enabled: bool = False, owner_authorized: bool = False,
                 timeout: float = 120):
        self.graph_base_url = graph_base_url.rstrip("/")
        self.graph_version = graph_version.strip("/")
        self.page_id = page_id
        self._token_resolver = token_resolver
        self._store = idempotency_store
        self._http_post = http_post
        self._enabled, self._authorized = enabled, owner_authorized
        self.timeout = timeout

    def _preflight(self, video_path: str | Path, metadata: BengaliMetadata,
                   dedupe_id: str, provider: str) -> tuple[Path, str, PublishResult | None]:
        if not dedupe_id or not dedupe_id.strip():
            raise ValueError("stable dedupe_id is required")
        cached = self._store.get(provider, dedupe_id)
        if cached:
            return Path(video_path), provider, PublishResult(cached.provider, cached.remote_id, cached.url, True)
        if not self.graph_base_url or not self.graph_version or not self.page_id:
            raise ValueError("graph_base_url, graph_version, and page_id are required")
        parsed = urlparse(self.graph_base_url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("graph_base_url must be an absolute HTTPS URL")
        video = Path(video_path)
        if not video.is_file() or video.stat().st_size <= 0:
            raise FileNotFoundError(video)
        validate_metadata(metadata)
        return video, provider, None

    def _post(self) -> Callable[..., Any]:
        post = self._http_post
        if post is None:
            try:
                import requests
            except ImportError:
                raise PublishError("Facebook publishing requires optional requests package") from None
            post = requests.post
        return post

    @staticmethod
    def _json(response: Any, operation: str) -> dict[str, Any]:
        if getattr(response, "status_code", 500) >= 400:
            raise PublishError(f"Facebook {operation} returned HTTP {response.status_code}")
        payload = response.json()
        if not isinstance(payload, dict):
            raise PublishError(f"Facebook {operation} returned an invalid response")
        return payload

    def publish_video(self, *, video_path: str | Path, metadata: BengaliMetadata,
                      dedupe_id: str, scheduled_at: datetime | None = None) -> PublishResult:
        require_publishing(self._enabled, self._authorized)
        video, provider, cached = self._preflight(video_path, metadata, dedupe_id, "facebook")
        if cached:
            return cached
        data: dict[str, str] = {"title": metadata.title, "description": metadata.description}
        if scheduled_at is not None:
            if scheduled_at.tzinfo is None or scheduled_at.utcoffset() is None:
                raise ValueError("scheduled_at must be timezone-aware")
            if scheduled_at <= datetime.now(timezone.utc):
                raise ValueError("scheduled_at must be in the future")
            data["published"] = "false"
            data["scheduled_publish_time"] = str(int(scheduled_at.timestamp()))
        token = self._token_resolver()
        if not token:
            raise PublishError("Facebook Page access token is empty")
        data["access_token"] = token
        endpoint = f"{self.graph_base_url}/{self.graph_version}/{self.page_id}/videos"
        try:
            with video.open("rb") as stream:
                response = self._post()(endpoint, data=data, files={"source": (video.name, stream)}, timeout=self.timeout)
            payload = self._json(response, "Page video upload")
            remote_id = str(payload["id"])
        except PublishError:
            raise
        except Exception as exc:
            raise PublishError(f"Facebook Page video publish failed ({type(exc).__name__})") from None
        result = PublishResult(provider, remote_id)
        self._store.put(provider, dedupe_id, result)
        return result

    def publish_reel(self, *, video_path: str | Path, metadata: BengaliMetadata,
                     dedupe_id: str, scheduled_at: datetime | None = None) -> PublishResult:
        """Publish an already validated 9:16 MP4 as a public Facebook Page Reel.

        Meta's Page Reels publishing flow in the referenced API version does not
        document future scheduling, so this method rejects scheduled_at explicitly.
        """
        require_publishing(self._enabled, self._authorized)
        if scheduled_at is not None:
            raise ValueError("Facebook Page Reels scheduling is not supported by this adapter")
        video, provider, cached = self._preflight(video_path, metadata, dedupe_id, "facebook_reels")
        if cached:
            return cached
        token = self._token_resolver()
        if not token:
            raise PublishError("Facebook Page access token is empty")
        post = self._post()
        graph_endpoint = f"{self.graph_base_url}/{self.graph_version}/{self.page_id}/video_reels"
        try:
            start_response = post(graph_endpoint,
                json={"upload_phase": "start", "access_token": token}, timeout=self.timeout)
            session = self._json(start_response, "Reels upload start")
            video_id = str(session["video_id"])
            upload_url = str(session["upload_url"])
            parsed_upload = urlparse(upload_url)
            if parsed_upload.scheme != "https" or parsed_upload.hostname != "rupload.facebook.com":
                raise PublishError("Meta returned an untrusted Reels upload host")
            headers = {"Authorization": f"OAuth {token}", "offset": "0",
                       "file_size": str(video.stat().st_size), "Content-Type": "application/octet-stream"}
            with video.open("rb") as stream:
                upload_response = post(upload_url, data=stream, headers=headers, timeout=self.timeout)
            upload = self._json(upload_response, "Reels binary upload")
            if upload.get("success") is not True:
                raise PublishError("Facebook Reels binary upload was not acknowledged")
            finish_response = post(graph_endpoint,
                data={"video_id": video_id, "upload_phase": "finish", "video_state": "PUBLISHED",
                      "title": metadata.title, "description": metadata.description, "access_token": token},
                timeout=self.timeout)
            finish = self._json(finish_response, "Reels publish")
            if finish.get("success") is not True:
                raise PublishError("Facebook Reels publish was not acknowledged")
        except PublishError:
            raise
        except Exception as exc:
            raise PublishError(f"Facebook Reels publish failed ({type(exc).__name__})") from None
        result = PublishResult(provider, video_id)
        self._store.put(provider, dedupe_id, result)
        return result
