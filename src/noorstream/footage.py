"""License-aware image collection from Wikimedia Commons.

Only Public Domain/CC0/CC BY/CC BY-SA file metadata is eligible for download. A
human must review the license and visual context before the image is eligible for
production. YouTube is never queried or downloaded.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import html
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import time
from typing import Any, Callable, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen


class FootageError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class CommonsAsset:
    title: str
    page_url: str
    download_url: str
    license_name: str
    license_url: str
    artist: str
    attribution: str
    mime_type: str
    file_size: int | None
    source_provider: str = "Wikimedia Commons"


@dataclass(frozen=True, slots=True)
class DownloadedAsset:
    path: Path
    manifest_path: Path
    asset: CommonsAsset
    sha256: str


_ALLOWED_SUFFIX = re.compile(r"^CC\s*-?BY(?:\s*-?SA)?\s*[0-9.]*$", re.I)
_ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".tif", ".tiff"}


def _clean(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("value", "")
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))).strip()


def _accepted_license(label: str) -> bool:
    normalized = re.sub(r"\s+", " ", label.strip())
    folded = normalized.casefold()
    if any(part in folded for part in ("noncommercial", "non-commercial", " nc", "no derivatives", " nd")):
        return False
    if "public domain" in folded or folded in {"cc0", "cc0 1.0", "cc zero"}:
        return True
    return bool(_ALLOWED_SUFFIX.fullmatch(normalized.replace("Creative Commons", "").strip()))


class WikimediaCommonsClient:
    API = "https://commons.wikimedia.org/w/api.php"
    MAX_DOWNLOAD_BYTES = 40 * 1024 * 1024

    def __init__(self, *, timeout: float = 30,
                 request_fn: Callable[[str, dict[str, str], float], bytes] | None = None):
        self.timeout = timeout
        self._request = request_fn or self._http_request

    @staticmethod
    def _http_request(url: str, headers: dict[str, str], timeout: float) -> bytes:
        request = Request(url, headers={**headers, "User-Agent": "NoorStreamAI/0.1 (free-license educational video project)"})
        try:
            with urlopen(request, timeout=timeout) as response:
                return response.read()
        except HTTPError as exc:
            raise FootageError(f"Wikimedia Commons request failed with HTTP {exc.code}") from None
        except (URLError, TimeoutError, OSError):
            raise FootageError("Wikimedia Commons request failed due to a network error") from None

    def search(self, query: str, *, limit: int = 15) -> list[CommonsAsset]:
        if not query.strip() or not 1 <= limit <= 50:
            raise ValueError("query must be non-empty and limit must be 1-50")
        params = {"action": "query", "format": "json", "formatversion": "2", "generator": "search",
                  "gsrsearch": query, "gsrnamespace": "6", "gsrlimit": str(limit), "prop": "imageinfo",
                  "iiprop": "url|extmetadata", "iiurlwidth": "1920"}
        url = self.API + "?" + urlencode(params)
        try:
            data = json.loads(self._request(url, {}, self.timeout))
            pages = data.get("query", {}).get("pages", [])
            if isinstance(pages, dict):
                pages = list(pages.values())
            assets: list[CommonsAsset] = []
            for page in pages:
                info = (page.get("imageinfo") or [{}])[0]
                meta = info.get("extmetadata", {})
                license_name = _clean(meta.get("LicenseShortName")) or _clean(meta.get("UsageTerms"))
                license_url = _clean(meta.get("LicenseUrl"))
                file_title = str(page.get("title", ""))
                download_url = str(info.get("url", ""))
                parsed_url = urlparse(download_url)
                if not file_title.startswith("File:") or not _accepted_license(license_name):
                    continue
                if parsed_url.scheme != "https" or parsed_url.hostname not in {"upload.wikimedia.org", "commons.wikimedia.org"}:
                    continue
                if Path(parsed_url.path).suffix.lower() not in _ALLOWED_EXT or not license_url.startswith("https://"):
                    continue
                artist = _clean(meta.get("Artist")) or _clean(meta.get("Credit"))
                custom_attribution = _clean(meta.get("Attribution"))
                author_text = artist or "Creator not stated in Commons metadata"
                attribution = (f"{custom_attribution}; {author_text}; {license_name}; {license_url}"
                               if custom_attribution else f"{author_text}; {license_name}; {license_url}")
                assets.append(CommonsAsset(file_title, "https://commons.wikimedia.org/wiki/" +
                    file_title.replace(" ", "_"), download_url, license_name, license_url, artist, attribution,
                    str(info.get("mime", mimetypes.guess_type(parsed_url.path)[0] or "application/octet-stream")),
                    int(info["size"]) if str(info.get("size", "")).isdigit() else None))
            return assets
        except FootageError:
            raise
        except (ValueError, KeyError, TypeError, IndexError):
            raise FootageError("Wikimedia Commons returned an invalid metadata response") from None

    def search_terms(self, bengali_terms: Sequence[str], english_terms: Sequence[str], *, limit_each: int = 10) -> list[CommonsAsset]:
        results: dict[str, CommonsAsset] = {}
        for term in list(bengali_terms) + list(english_terms):
            for asset in self.search(term, limit=limit_each):
                results.setdefault(asset.title, asset)
        return list(results.values())

    def download(self, asset: CommonsAsset, directory: str | Path, *, max_bytes: int | None = None) -> DownloadedAsset:
        parsed = urlparse(asset.download_url)
        if parsed.scheme != "https" or parsed.hostname not in {"upload.wikimedia.org", "commons.wikimedia.org"}:
            raise FootageError("Download host is outside the allowed Wikimedia Commons domains")
        if not _accepted_license(asset.license_name) or not asset.license_url.startswith("https://"):
            raise FootageError("Asset license is not in the accepted derivative-use policy")
        suffix = Path(parsed.path).suffix.lower()
        if suffix not in _ALLOWED_EXT:
            raise FootageError("Only supported image files may be downloaded")
        target_dir = Path(directory)
        target_dir.mkdir(parents=True, exist_ok=True)
        identity = hashlib.sha256((asset.title + asset.download_url).encode()).hexdigest()
        target, manifest = target_dir / f"{identity}{suffix}", target_dir / f"{identity}.license.json"
        if target.exists() and manifest.exists():
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            return DownloadedAsset(target, manifest, asset, digest)
        req = Request(asset.download_url, headers={"User-Agent": "NoorStreamAI/0.1 (free-license educational video project)"})
        limit = min(max_bytes or self.MAX_DOWNLOAD_BYTES, self.MAX_DOWNLOAD_BYTES)
        try:
            with urlopen(req, timeout=self.timeout) as response, target.open("wb") as output:
                if urlparse(response.geturl()).hostname not in {"upload.wikimedia.org", "commons.wikimedia.org"}:
                    raise FootageError("Wikimedia redirected the download outside its allowed hosts")
                if not response.headers.get_content_type().startswith("image/"):
                    raise FootageError("Commons file response is not an image")
                total, digest = 0, hashlib.sha256()
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > limit:
                        raise FootageError(f"Image exceeds the configured {limit}-byte download limit")
                    output.write(chunk)
                    digest.update(chunk)
            record = {**asdict(asset), "local_file": target.name, "sha256": digest.hexdigest(),
                      "downloaded_at_epoch": int(time.time()), "review_state": "license_metadata_captured_review_pending",
                      "may_use_in_video": False}
            manifest.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            return DownloadedAsset(target, manifest, asset, digest.hexdigest())
        except FootageError:
            target.unlink(missing_ok=True)
            raise
        except (HTTPError, URLError, TimeoutError, OSError):
            target.unlink(missing_ok=True)
            raise FootageError("Commons image download failed") from None


def approve_commons_asset(manifest_path: str | Path, *, reviewer_id: str, review_note: str) -> Path:
    """Record human license/context review, gated by protected reviewer-ID config."""
    from datetime import datetime, timezone

    manifest_file = Path(manifest_path)
    if not reviewer_id.strip() or not review_note.strip():
        raise FootageError("A trusted reviewer ID and review note are required")
    trusted = {value.strip().casefold() for value in os.getenv("FOOTAGE_APPROVER_IDS", "").split(",") if value.strip()}
    if not trusted or reviewer_id.strip().casefold() not in trusted:
        raise FootageError("Reviewer is not in the configured footage-approver allowlist")
    try:
        record = json.loads(manifest_file.read_text(encoding="utf-8"))
        local_file = manifest_file.parent / record["local_file"]
        if not local_file.is_file() or hashlib.sha256(local_file.read_bytes()).hexdigest() != record["sha256"]:
            raise FootageError("Image checksum does not match the license manifest")
        if not _accepted_license(str(record["license_name"])) or not str(record["license_url"]).startswith("https://"):
            raise FootageError("Image license does not meet the accepted derivative-use policy")
        if record.get("source_provider") != "Wikimedia Commons":
            raise FootageError("Only a verified Wikimedia Commons source manifest is supported")
        record.update({"review_state": "approved_for_video", "may_use_in_video": True,
                       "reviewed_by": reviewer_id.strip(), "review_note": review_note.strip(),
                       "reviewed_at": datetime.now(timezone.utc).isoformat()})
        manifest_file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return manifest_file
    except FootageError:
        raise
    except (OSError, ValueError, KeyError, TypeError):
        raise FootageError("License manifest is invalid or unreadable") from None
