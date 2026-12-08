# External API source notes

Checked 2026-12-08. These references inform code-level adapters only; no source credentials or publishing credentials were used in the development session.

## Islamic research

Quran Foundation says its Content APIs provide scholarly verified Quran text, translations, tafsir and recitations, while users must respect source rights and display Quran content unaltered. Its versioned by-verse-key endpoint accepts `chapter:verse`, a `translations` resource ID and returns `verse.verse_key`, Uthmani text and translation records. The backend OAuth2 client-credentials flow uses an approved content scope; the API request must send `x-auth-token` and `x-client-id`. See [1] [2] [3].

Sunnah.com says its API requires an API key requested through its official repository. Its published OpenAPI spec defines `https://api.sunnah.com/v1/`, `X-API-Key`, `GET /collections/{collectionName}/hadiths/{hadithNumber}`, and a Hadith record with language-specific `body` and optional `grades` (`graded_by`, `grade`). The implementation therefore blocks records with no grade and retains every returned grade rather than choosing one silently. See [4] [5] [6].

## Visual asset licensing

Wikimedia Commons API guidance shows `prop=imageinfo` and `iiprop=extmetadata` return metadata from the file page. The collector captures the source page, license label/URL, artist/credit, attribution, content type and SHA-256. Its allowlist is deliberately limited to Public Domain, CC0, CC BY and CC BY-SA; it excludes NC, ND and unknown licenses because monetized reuse or adaptation may not be authorized. Commons metadata is not a legal guarantee, so manifests retain a review-pending state. See [7] [8].

## Publishing APIs

Google's official YouTube Data API upload guide uses `videos.insert` with resumable upload, metadata in `snippet`, privacy/scheduling in `status`, and the `youtube.upload` OAuth scope. Scheduled uploads use private visibility plus `publishAt` (UTC RFC3339). See [9] [10].

Meta's official Facebook Page video guide requires Page access permissions including `pages_show_list`, `pages_read_engagement` and `pages_manage_posts`; it documents the Page `/{PAGE_ID}/videos` publishing path and resumable upload handles. Meta's Reels guide (updated July 30, 2026, v27.0 examples) specifies `POST /{PAGE_ID}/video_reels` with `upload_phase=start`, binary upload to the returned `rupload.facebook.com` URL using OAuth authorization, byte offset and file size headers, then `upload_phase=finish` with `video_state=PUBLISHED`. It specifies public Page Reels, 9:16 video, 3–90 seconds, and a limit of 30 API-published Reels per moving 24-hour period. The guide does not provide a scheduled-publishing field for this flow, so the adapter rejects scheduled Reels. See [11] [12].

## References

[1]: https://api-docs.quran.foundation/ "Quran Foundation API Docs"
[2]: https://api-docs.quran.foundation/docs/content_apis_versioned/4.0.0/verses-by-verse-key/ "Quran Foundation — By Specific Verse By Key"
[3]: https://api-docs.quran.foundation/docs/quickstart/manual-authentication/ "Quran Foundation — Manual Authentication for Content APIs"
[4]: https://sunnah.com/developers "Sunnah.com Developers"
[5]: https://raw.githubusercontent.com/sunnah-com/api/master/spec.v1.yml "Sunnah.com official API OpenAPI specification"
[6]: https://github.com/sunnah-com/api "Sunnah.com official API repository"
[7]: https://commons.wikimedia.org/wiki/Commons:API/MediaWiki "Wikimedia Commons MediaWiki API examples"
[8]: https://www.mediawiki.org/wiki/API:Search "MediaWiki API Search"
[9]: https://developers.google.com/youtube/data/guides/uploading_a_video "YouTube Data API — Upload a Video"
[10]: https://developers.google.com/youtube/data/guides/using_resumable_upload_protocol "YouTube Data API — Resumable Uploads"
[11]: https://developers.facebook.com/documentation/video-api/guides/publishing "Meta — Publish with the Video API"
[12]: https://developers.facebook.com/documentation/video-api/guides/reels-publishing "Meta — Reels Publishing API"
