"""Retrieval-backed reference checks for Quran Foundation and Sunnah.com.

API facts were checked against the official docs: Quran Foundation Content API v4
uses OAuth2 client credentials and x-auth-token/x-client-id headers; Sunnah.com
requires an API key in X-API-Key and returns grade records. Network operations only
happen when the caller explicitly invokes a client method.
"""
from __future__ import annotations

from dataclasses import dataclass
from html import unescape
import base64
import json
import os
import re
import time
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from .config import require_secret
from .research import Source, SourceKind


class VerificationError(RuntimeError):
    """Safe-to-display source/API verification failure."""


@dataclass(frozen=True, slots=True)
class QuranReference:
    chapter: int
    verse: int

    @classmethod
    def parse(cls, value: str) -> "QuranReference":
        match = re.fullmatch(r"\s*(\d{1,3}):(\d{1,3})\s*", value)
        if not match:
            raise ValueError("Quran reference must use chapter:verse, e.g. 2:255")
        chapter, verse = map(int, match.groups())
        if not 1 <= chapter <= 114 or verse < 1:
            raise ValueError("Quran reference is outside the permitted numeric range")
        return cls(chapter, verse)

    @property
    def key(self) -> str:
        return f"{self.chapter}:{self.verse}"


@dataclass(frozen=True, slots=True)
class VerifiedQuranPassage:
    reference: QuranReference
    arabic_text: str
    translation_text: str
    translation_id: int
    translation_name: str
    source: Source


@dataclass(frozen=True, slots=True)
class HadithGrade:
    graded_by: str
    grade: str


@dataclass(frozen=True, slots=True)
class VerifiedHadith:
    collection: str
    hadith_number: str
    language_texts: tuple[tuple[str, str], ...]
    grades: tuple[HadithGrade, ...]
    source: Source


class QuranFoundationClient:
    AUTH_BASE = {"prelive": "https://prelive-oauth2.quran.foundation",
                 "production": "https://oauth2.quran.foundation"}
    API_BASE = {"prelive": "https://apis-prelive.quran.foundation",
                "production": "https://apis.quran.foundation"}

    def __init__(self, *, env: str | None = None, timeout: float = 30,
                 request_fn: Callable[[str, dict[str, str], bytes | None, float], bytes] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.env = env or os.getenv("QF_ENV", "prelive")
        if self.env not in self.API_BASE:
            raise ValueError("QF_ENV must be prelive or production")
        self.timeout = timeout
        self._request = request_fn or self._http_request
        self._clock = clock
        self._token: str | None = None
        self._token_expiry = 0.0

    @staticmethod
    def _http_request(url: str, headers: dict[str, str], body: bytes | None, timeout: float) -> bytes:
        request = Request(url, data=body, headers=headers, method="POST" if body is not None else "GET")
        try:
            with urlopen(request, timeout=timeout) as response:
                return response.read()
        except HTTPError as exc:
            raise VerificationError(f"Quran Foundation request failed with HTTP {exc.code}") from None
        except (URLError, TimeoutError, OSError):
            raise VerificationError("Quran Foundation request failed due to a network error") from None

    def _access_token(self) -> str:
        if self._token and self._clock() < self._token_expiry:
            return self._token
        client_id = require_secret("QF_CLIENT_ID")
        client_secret = require_secret("QF_CLIENT_SECRET")
        scope = os.getenv("QF_SCOPE", "content.quran.read content.translations.read").strip()
        basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
        body = urlencode({"grant_type": "client_credentials", "scope": scope}).encode()
        raw = self._request(self.AUTH_BASE[self.env] + "/oauth2/token",
                            {"Authorization": f"Basic {basic}",
                             "Content-Type": "application/x-www-form-urlencoded",
                             "User-Agent": "NoorStreamAI/0.1"}, body, self.timeout)
        try:
            data = json.loads(raw)
            token = str(data["access_token"])
            lifetime = max(60, int(data.get("expires_in", 3600)) - 60)
        except (ValueError, KeyError, TypeError):
            raise VerificationError("Quran Foundation returned an invalid token response") from None
        self._token = token
        self._token_expiry = self._clock() + lifetime
        return token

    def fetch_ayah(self, reference: str, *, translation_id: int,
                   translation_name: str, language_name: str = "Bengali") -> VerifiedQuranPassage:
        ref = QuranReference.parse(reference)
        if translation_id <= 0 or not translation_name.strip():
            raise ValueError("A reviewed, positive translation ID and name are required")
        query = urlencode({"translations": str(translation_id), "fields": "text_uthmani"})
        url = (self.API_BASE[self.env] + "/content/api/v4/verses/by_key/" +
               quote(ref.key, safe=":") + "?" + query)
        headers = {"x-auth-token": self._access_token(),
                   "x-client-id": require_secret("QF_CLIENT_ID"),
                   "User-Agent": "NoorStreamAI/0.1"}
        try:
            response = json.loads(self._request(url, headers, None, self.timeout))
            verse = response["verse"]
            if verse.get("verse_key") != ref.key:
                raise VerificationError("Quran API returned a different verse reference")
            translations = [item for item in verse.get("translations", [])
                            if int(item.get("resource_id", item.get("id", -1))) == translation_id]
            if len(translations) != 1:
                raise VerificationError("Requested translation is missing or ambiguous")
            translation = translations[0]
            actual_language = str(translation.get("language_name", ""))
            if actual_language.casefold() != language_name.casefold():
                raise VerificationError("Configured translation is not in the expected language")
            arabic = str(verse.get("text_uthmani", "")).strip()
            text = unescape(re.sub(r"<[^>]+>", " ", str(translation.get("text", "")))).strip()
            if not arabic or not text:
                raise VerificationError("Quran API returned incomplete verse text")
        except VerificationError:
            raise
        except (ValueError, KeyError, TypeError, IndexError):
            raise VerificationError("Quran Foundation returned an invalid verse response") from None
        source = Source(id=f"qf-{ref.chapter}-{ref.verse}-t{translation_id}", kind=SourceKind.QURAN,
                        title=f"Quran Foundation — {translation_name}",
                        url=f"https://quran.com/{ref.chapter}/{ref.verse}", locator=f"{ref.chapter}:{ref.verse}",
                        verified=True, attribution="Use the translation under its source rights; preserve wording and attribution.")
        return VerifiedQuranPassage(ref, arabic, text, translation_id, translation_name, source)


class SunnahClient:
    """Sunnah.com official API client; do not invent missing grades or references."""
    def __init__(self, *, base_url: str = "https://api.sunnah.com/v1", timeout: float = 30,
                 request_fn: Callable[[str, dict[str, str], float], bytes] | None = None):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._request = request_fn or self._http_request

    @staticmethod
    def _http_request(url: str, headers: dict[str, str], timeout: float) -> bytes:
        request = Request(url, headers=headers)
        try:
            with urlopen(request, timeout=timeout) as response:
                return response.read()
        except HTTPError as exc:
            raise VerificationError(f"Sunnah.com request failed with HTTP {exc.code}") from None
        except (URLError, TimeoutError, OSError):
            raise VerificationError("Sunnah.com request failed due to a network error") from None

    def fetch_hadith(self, collection: str, hadith_number: str) -> VerifiedHadith:
        collection = collection.strip().lower()
        hadith_number = hadith_number.strip()
        if not re.fullmatch(r"[a-z0-9_-]+", collection) or not re.fullmatch(r"[a-zA-Z0-9._-]+", hadith_number):
            raise ValueError("Hadith collection and number must be plain identifiers")
        key = require_secret("SUNNAH_API_KEY")
        url = f"{self.base_url}/collections/{quote(collection, safe='')}/hadiths/{quote(hadith_number, safe='')}"
        try:
            data = json.loads(self._request(url, {"X-API-Key": key, "User-Agent": "NoorStreamAI/0.1"}, self.timeout))
            returned_collection = str(data.get("collection", "")).casefold()
            returned_number = str(data.get("hadithNumber", ""))
            if returned_collection != collection.casefold() or returned_number != hadith_number:
                raise VerificationError("Sunnah.com returned a different Hadith reference")
            records = data.get("hadith", [])
            grades: list[HadithGrade] = []
            texts: list[tuple[str, str]] = []
            for record in records:
                lang, body = str(record.get("lang", "")).strip(), str(record.get("body", "")).strip()
                if lang and body:
                    texts.append((lang, body))
                for grade in record.get("grades", []) or []:
                    label, grader = str(grade.get("grade", "")).strip(), str(grade.get("graded_by", "")).strip()
                    if label:
                        grades.append(HadithGrade(grader, label))
            if not texts:
                raise VerificationError("Sunnah.com returned no hadith text")
            unique_grades = tuple(dict.fromkeys(grades))
            grade_text = "; ".join(f"{g.grade} ({g.graded_by or 'grader not stated'})" for g in unique_grades)
            source = Source(id=f"sunnah-{collection}-{hadith_number}", kind=SourceKind.HADITH,
                            title=f"Sunnah.com — {collection}",
                            url=f"https://sunnah.com/{quote(collection, safe='')}:{quote(hadith_number, safe='')}",
                            locator=f"{collection} {hadith_number}", verified=bool(unique_grades),
                            grading=grade_text or None)
        except VerificationError:
            raise
        except (ValueError, KeyError, TypeError):
            raise VerificationError("Sunnah.com returned an invalid Hadith response") from None
        if not unique_grades:
            raise VerificationError("Hadith is held: the source returned no authenticity grading")
        return VerifiedHadith(collection, hadith_number, tuple(texts), unique_grades, source)
