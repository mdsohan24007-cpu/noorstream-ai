# Configuration and security

The program reads environment variables from its process. It does not load `.env` files automatically. `.env.example` contains names and defaults only. Put actual credentials in a protected secret manager or protected runtime environment and never in Git, workflow output, logs, task text or generated artifacts.

## Production and review settings

| Variable | Default | Purpose |
|---|---:|---|
| `DAILY_LONG_VIDEO_TARGET` | `3` | Accepted range: 3–5. |
| `SHORTS_PER_LONG` | `2` | Intended default; the local episode builder can be passed an explicit count. |
| `STATE_DB` | `state/noorstream.sqlite3` | SQLite jobs, checkpoints and confirmed upload records. |
| `OUTPUT_DIR` | `output` | Media and artifact root. |
| `PRODUCTION_TIMEZONE` | `Asia/Dhaka` | Local calendar timezone for slot planning. |
| `PUBLISH_TIMES` | first N of `07:00,12:00,18:00,15:00,20:00` | Comma-separated local slot times; distinct valid `HH:MM` values required. |
| `APPROVED_SCHOLAR_IDS` | unset | Comma-separated reviewer identifiers accepted by the script-draft approval method. Protect this setting; there is no authenticated reviewer UI, so a caller-supplied string is not identity verification. |
| `FOOTAGE_APPROVER_IDS` | unset | Comma-separated reviewer identifiers accepted when marking a Commons image manifest approved. A source/license/context note and checksum check are required. |
| `BENGALI_ASR_MODEL_DIR` | unset | Local faster-whisper model directory; the aligner itself requires the path as an argument and will not download models. |
| `PUBLISHING_ENABLED` | `false` | Global software guard. Leave off until the owner separately authorizes a platform test. |
| `PUBLISHING_AUTHORIZED` | `false` | Independent explicit authorization boolean; setting it does not perform account OAuth or establish actual consent. |

The allowlists are application-level gates only. Put their values in protected runtime configuration and establish reviewer identity outside this package before relying on them.

## Islamic research API settings

Quran Foundation Content API retrieval requires `QF_CLIENT_ID`, `QF_CLIENT_SECRET`, `QF_SCOPE`, and optional `QF_ENV=prelive|production`. The adapter defaults to prelive; production base URLs are used only when `QF_ENV=production`. Confirm the permitted API scope and translation resource ID from your approved Quran Foundation application. `fetch_ayah()` matches exact verse key and requested translation resource/language. This is source retrieval, not religious interpretation review.

Sunnah.com lookup requires `SUNNAH_API_KEY`. The adapter requests an exact collection and Hadith number and fails closed when the returned record has no grading. Do not treat one grading as consensus when scholars disagree.

## AI provider registry

`AI_PROVIDERS_JSON` is a non-secret registry. For example:

```json
[
  {
    "name": "provider-name",
    "base_url": "https://api.example/v1",
    "model": "MODEL_ID_CONFIRMED_FOR_YOUR_ACCOUNT",
    "key_envs": ["PROVIDER_API_KEY_1", "PROVIDER_API_KEY_2"],
    "enabled": true
  }
]
```

Only configure model IDs confirmed for your provider account. Provider key values belong in secret storage. The current registry supports the OpenAI-compatible chat-completions request contract; provider quotas/usage are not persisted.

## Voice, subtitles and FFmpeg

Install `.[voice]` for the optional `edge-tts` executable. Its default voice is `bn-BD-PradeepNeural`. Edge TTS sends narration text to an external service; do not use it for sensitive drafts unless that data transfer is approved. The eSpeak fallback is permitted only when the installed voice inventory advertises Bengali; do not substitute another language.

Install `.[asr]` and provide a **pre-downloaded local** faster-whisper multilingual model directory for word-timestamped Bengali alignment. ASR must identify Bengali and the recognized transcript must pass the configured word error threshold against the approved script. Model download and model provenance are not automated. FFmpeg and FFprobe must be installed on `PATH`; a Bengali font such as Noto Sans Bengali with complex-script support is required.

## Upload adapters and external permissions

YouTube accepts a lazy credential resolver and uses the official Data API client when its optional extra is installed. OAuth client/token creation, secure token refresh and account selection are not implemented. Facebook uses a configurable Graph API base/version and lazy Page-token resolver. Reels require the Page video-reels permission flow; Page access permissions and app review requirements are provider-managed. Reels scheduling and interrupted binary-transfer resume are not implemented.

Both platforms remain disabled unless their adapter instance receives both `enabled=True` and `owner_authorized=True`. Do not pass these flags until the owner supplies platform credentials and explicitly authorizes a controlled test. Use a durable `StateStore` as the adapter idempotency store. Successful remote results persist; there remains an unavoidable ambiguity if a remote platform accepts an upload but the network fails before the response is recorded.

Never place API keys, OAuth access/refresh tokens, Page tokens, private client JSON or user account credentials in the repository. The app does not configure upload credentials from `.env.example`.

## GitHub Actions

The checked-in workflow runs tests only. It does not schedule or execute daily production. Do not add publishing permissions or secrets until the owner authorizes a controlled test and required account integrations are implemented.

## Stale worker jobs

`recover-stale` moves old `running` scheduled jobs to `blocked` and records a sanitized event. It never retries automatically because a crashed worker may have left partial artifacts. Inspect the job and its artifacts before allowing another attempt:

```bash
noorstream recover-stale --kind scheduled_long_video --older-than-minutes 120
noorstream status
noorstream requeue-job <job-id> --confirm-manual-review --max-attempts 3
```

This is a local CLI confirmation, not an authenticated operator interface, heartbeat, or resumable media-stage worker.
