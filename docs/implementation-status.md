# Implementation status (2026-12-09)

NoorStream AI is **not production-ready**. The initial implementation was merged to `main` in PR #1. The pushed follow-up branch `feature/noorstream-ops-recovery` adds guarded stale-job recovery controls and updates the status documentation. Automatic publishing remains disabled.

## Implemented

The Python package and CLI validate configuration and exactly five Bengali Q&A items. Script drafting is evidence-limited and held for review. Quran Foundation and Sunnah.com adapters retrieve exact requested records; Quran retrieval checks the verse and translation resource/language, while Hadith retrieval retains returned grades and blocks ungraded records. These checks establish source-record matches, not semantic religious accuracy.

Script and Wikimedia Commons image review gates are implemented. Commons candidate retrieval is limited to stated permissive licenses and records attribution and checksums. Images need human license and context approval before production use. The media modules include Bengali-first Edge TTS, local faster-whisper subtitle alignment, FFmpeg audio normalization, Full HD landscape rendering, vertical Q&A Shorts, thumbnails, and Bengali metadata checks.

The local `build-episode` path accepts a reviewed script and reviewed image manifest, validates narration duration and media geometry, generates two Shorts by default, and does not publish. YouTube and Facebook Page/Reels adapters have guards that default off, separate platform attempts, and SQLite records for confirmed uploads. Dhaka-time slot planning and bounded queue attempts exist, but they need an external caller.

The follow-up branch adds `recover-stale`, which moves stale scheduled jobs to `blocked`, and `requeue-job`, which requires an explicit manual-review flag and respects the attempt cap. It does not retry stale jobs automatically. See [configuration and commands](configuration.md#stale-worker-jobs).

## Tests and checks

The latest complete suite passed **76 tests** using `PYTHONPATH=src python3 -m unittest discover -s tests -v`. Python compilation, `git diff --check`, and CLI help smoke tests for `recover-stale` and `requeue-job` also passed.

An automated FFmpeg/FFprobe integration test created a two-second 1920×1080 landscape video and a 1080×1920 Short from synthetic Bengali captions, a generated tone, and a test image. It checked output dimensions, duration, and audio streams. This is a render-path test, not a five-to-seven-minute episode or voice-quality acceptance test.

## Not acceptance-tested

No live Quran Foundation or Sunnah.com API run with credentials has been completed. No natural Bengali male voice or genuine Bengali ASR run has been completed. In the checked sandbox, Edge TTS and faster-whisper packages and a local ASR model were absent. No Bengali speech was synthesized or sent to an external service.

No 5–7 minute Full HD episode build, real-speech subtitle inspection, or two-Short end-to-end run has been completed. Commons has not had a live licensing acceptance run, and the system has no free video-footage source. No YouTube or Facebook credentialed upload, account-specific quota or policy test, or live API recovery test has been performed.

## Remaining gaps

Source retrieval does not validate paraphrase meaning, resolve grading differences, or replace qualified scholarly review. The reviewer allowlist checks caller-supplied IDs and does not authenticate people.

There is no production worker, durable dispatcher, phone dashboard, alerting, media-stage resume, or automatic retry/backoff across production stages. Stale jobs can be quarantined and explicitly requeued after inspection, but there is no heartbeat or authenticated operator UI.

YouTube OAuth onboarding and secure token refresh are not implemented. Facebook Reels interrupted-transfer recovery and scheduling are not implemented. If a provider accepts an upload but its response is lost, duplicate-upload risk remains. CI runs tests only; there is no production schedule or automatic publisher. The system has not demonstrated 3–5 completed long videos per day.

## GitHub and publishing state

PR #1 is merged to `main`. The follow-up branch `feature/noorstream-ops-recovery` is pushed and tracks `origin/feature/noorstream-ops-recovery`; it is ready for review. No publishing credentials were read or used. YouTube and Facebook publishing remain disabled, and no video has been published.
