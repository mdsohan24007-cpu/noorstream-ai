"""YouTube Data API v3 publishing through its official resumable upload client.

No OAuth flow or credential persistence is implemented. Supply an explicit, lazy
credential resolver; the optional google-api-python-client is imported only after
the two-part publishing guard passes. Scheduling uses private visibility plus
publishAt (UTC RFC3339), as required by the YouTube API.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .publishing import IdempotencyStore, PublishError, PublishResult, require_publishing
from .seo import BengaliMetadata, validate_metadata


def _publish_at(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("scheduled_at must be timezone-aware")
    if value <= datetime.now(timezone.utc):
        raise ValueError("scheduled_at must be in the future")
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class YouTubePublisher:
    def __init__(self, *, credential_resolver: Callable[[], Any],
                 client_factory: Callable[[Any], Any] | None = None,
                 media_upload_factory: Callable[..., Any] | None = None,
                 idempotency_store: IdempotencyStore,
                 enabled: bool = False, owner_authorized: bool = False):
        self._credential_resolver = credential_resolver
        self._client_factory = client_factory
        self._media_upload_factory = media_upload_factory
        self._store = idempotency_store
        self._enabled = enabled
        self._authorized = owner_authorized

    def publish(self, *, video_path: str | Path, metadata: BengaliMetadata,
                dedupe_id: str, category_id: str = "27", thumbnail_path: str | Path | None = None,
                scheduled_at: datetime | None = None) -> PublishResult:
        require_publishing(self._enabled, self._authorized)
        if not dedupe_id or not dedupe_id.strip():
            raise ValueError("stable dedupe_id is required")
        cached = self._store.get("youtube", dedupe_id)
        if cached:
            return PublishResult(cached.provider, cached.remote_id, cached.url, True)
        video = Path(video_path)
        if not video.is_file():
            raise FileNotFoundError(video)
        validate_metadata(metadata)
        publish_at = _publish_at(scheduled_at)
        # Credentials and optional third-party client are deliberately resolved only past guard.
        credentials = self._credential_resolver()
        if self._client_factory is None:
            try:
                from googleapiclient.discovery import build
            except ImportError as exc:
                raise PublishError("YouTube publishing requires optional google-api-python-client") from exc
            client = build("youtube", "v3", credentials=credentials, cache_discovery=False)
        else:
            client = self._client_factory(credentials)
        media_upload = self._media_upload_factory
        if media_upload is None:
            try:
                from googleapiclient.http import MediaFileUpload
            except ImportError as exc:
                raise PublishError("YouTube publishing requires optional google-api-python-client") from exc
            media_upload = MediaFileUpload
        body: dict[str, Any] = {"snippet": {"title": metadata.title,
                "description": metadata.description, "tags": list(metadata.tags), "categoryId": str(category_id)},
                "status": {"privacyStatus": "private" if publish_at else "public"}}
        if publish_at:
            body["status"]["publishAt"] = publish_at
        try:
            request = client.videos().insert(part="snippet,status", body=body,
                media_body=media_upload(str(video), chunksize=8 * 1024 * 1024, resumable=True))
            response = request.execute()
            remote_id = str(response["id"])
            if thumbnail_path is not None:
                thumbnail = Path(thumbnail_path)
                if not thumbnail.is_file():
                    raise FileNotFoundError(thumbnail)
                client.thumbnails().set(videoId=remote_id,
                    media_body=media_upload(str(thumbnail), resumable=True)).execute()
        except Exception as exc:
            if isinstance(exc, (FileNotFoundError, ValueError)):
                raise
            raise PublishError(f"YouTube publish failed ({type(exc).__name__})") from None
        result = PublishResult("youtube", remote_id, f"https://www.youtube.com/watch?v={remote_id}")
        self._store.put("youtube", dedupe_id, result)
        return result
